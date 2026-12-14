/* Accounts & Results database and account detail workspace. */
import { icon, toast } from "../../lib/dom.js";
import { formatDate, formatNumber, relativeTime, titleCase, truncate } from "../../lib/format.js";
import {
  badge, card, downloadFile, emptyState, errorBlock, formError, formatDate as fmtDate,
  loadingBlock, openModal, pageHead, pagination, queryParams, selectField,
  showFormError, statusBadge, textField, textareaField, toneForScore,
  workspaceLine, formatNumber as num,
} from "./shared.js";
import { showAlert, showConfirm, showPrompt } from "../../lib/alert.js";

const STAGES = ["discovered", "qualified", "contacted", "replied", "meeting", "won", "lost"];
const CLASSIFICATIONS = [
  ["newly_discovered", "Newly Discovered"],
  ["awaiting_review", "Awaiting Review"], ["qualified", "Qualified"],
  ["high_priority", "High Priority"], ["has_verified_contacts", "Has Verified Contacts"],
  ["needs_enrichment", "Needs Enrichment"], ["contacted", "Contacted"],
  ["replied", "Replied"], ["meeting", "Meetings"], ["won", "Won"], ["lost", "Lost"],
];
const SORTS = [
  ["lead_desc", "Lead score (high → low)"], ["lead_asc", "Lead score (low → high)"],
  ["fit_desc", "Fit score"], ["intent_desc", "Intent score"],
  ["newest", "Newest discovered"], ["oldest", "Oldest discovered"],
  ["name_asc", "Name A → Z"], ["updated", "Recently updated"],
];

function optionList(items, selected, allLabel = "All") {
  return `<option value="">${allLabel}</option>${items.map((item) => {
    const value = typeof item === "string" ? item : item.value;
    const label = typeof item === "string" ? titleCase(item) : (item.label || item.value);
    return `<option value="${escapeAttr(value)}"${String(selected) === String(value) ? " selected" : ""}>${escapeAttr(label)}${item.count != null ? ` (${item.count})` : ""}</option>`;
  }).join("")}`;
}

function escapeAttr(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/"/g, "&quot;")
    .replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

const PITCH_CHANNELS = [
  ["sms", "SMS"], ["whatsapp", "WhatsApp"], ["linkedin", "LinkedIn"],
];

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

function pitchCopyText(pitch) {
  const blocks = [];
  if (pitch.subject) blocks.push(`Subject: ${pitch.subject}`);
  if (pitch.email_body) blocks.push(pitch.email_body);
  for (const [key, label] of PITCH_CHANNELS) {
    if (pitch[key]) blocks.push(`${label}:\n${pitch[key]}`);
  }
  return blocks.join("\n\n").trim();
}

function setParam(params, key, value) {
  if (value === "" || value == null) params.delete(key);
  else params.set(key, String(value));
}

function savedViewMarkup(views, params) {
  const activeKeys = Array.from(params.keys()).filter(
    (key) => !["page", "page_size"].includes(key),
  );
  return `<div class="lf-saved-views">
    <label class="lf-filter-inline"><span>Saved view</span>
      <select class="lf-select lf-select--sm" id="lf-saved-view-select">
        <option value="">Choose a saved view…</option>
        ${views.map((view) => `<option value="${escapeAttr(view.id)}">${escapeAttr(view.name)}</option>`).join("")}
      </select>
    </label>
    <button type="button" class="lf-btn lf-btn--sm" id="lf-apply-view">Apply</button>
    <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" id="lf-save-view">${icon("plus", 13)} Save current view</button>
    <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" id="lf-delete-view" disabled>Delete</button>
    <span class="lf-filter-period">${activeKeys.length ? `${activeKeys.length} active filter(s)` : "No active filters"}</span>
  </div>`;
}

function filterPanel(facets, params) {
  return `<form class="lf-filter-panel" id="accounts-filter-form">
    <div class="lf-filter-search">
      ${icon("search", 15)}
      <input class="lf-input" type="search" name="q" value="${escapeAttr(params.get("q") || "")}" placeholder="Search name, domain, industry, location, description…">
    </div>
    <div class="lf-filter-grid">
      <label class="lf-field"><span class="lf-label">Classification</span>
        <select class="lf-select" name="classification">${optionList(CLASSIFICATIONS.map(([value, label]) => ({ value, label })), params.get("classification"), "All accounts")}</select>
      </label>
      <label class="lf-field"><span class="lf-label">Sales stage</span>
        <select class="lf-select" name="stage">${optionList(STAGES, params.get("stage"), "All stages")}</select>
      </label>
      <label class="lf-field"><span class="lf-label">Industry</span>
        <select class="lf-select" name="category">${optionList(facets.categories || [], params.get("category"), "All industries")}</select>
      </label>
      <label class="lf-field"><span class="lf-label">Location</span>
        <select class="lf-select" name="location">${optionList(facets.locations || [], params.get("location"), "All locations")}</select>
      </label>
      <label class="lf-field"><span class="lf-label">Qualification</span>
        <select class="lf-select" name="qualification">${optionList([
          { value: "unreviewed", label: "Unreviewed" }, { value: "accepted", label: "Accepted" },
          { value: "rejected", label: "Rejected" }, { value: "needs_research", label: "Needs research" },
        ], params.get("qualification"), "All qualification states")}</select>
      </label>
      <label class="lf-field"><span class="lf-label">Contacts</span>
        <select class="lf-select" name="has_contacts">${optionList([
          { value: "yes", label: "Has contacts" }, { value: "no", label: "No contacts yet" },
        ], params.get("has_contacts"), "Any contact state")}</select>
      </label>
      <label class="lf-field"><span class="lf-label">Verified email</span>
        <select class="lf-select" name="email_verified">${optionList([
          { value: "yes", label: "Has verified email" }, { value: "no", label: "No verified email" },
        ], params.get("email_verified"), "Any email state")}</select>
      </label>
      <label class="lf-field"><span class="lf-label">Discovery source</span>
        <select class="lf-select" name="source">${optionList(facets.sources || [], params.get("source"), "All sources")}</select>
      </label>
      <label class="lf-field"><span class="lf-label">Campaign</span>
        <select class="lf-select" name="campaign_id" id="accounts-campaign-filter"><option value="">All campaigns</option></select>
      </label>
      <label class="lf-field"><span class="lf-label">Signal type</span>
        <select class="lf-select" name="signal_type">${optionList([
          "hiring", "expansion", "technology", "news", "procurement", "operational", "other",
        ], params.get("signal_type"), "Any signal")}</select>
      </label>
      <label class="lf-field"><span class="lf-label">Lead score</span>
        <div class="lf-range-row">
          <input class="lf-input" type="number" name="min_lead_score" min="0" max="100" placeholder="Min" value="${escapeAttr(params.get("min_lead_score") || "")}">
          <input class="lf-input" type="number" name="max_lead_score" min="0" max="100" placeholder="Max" value="${escapeAttr(params.get("max_lead_score") || "")}">
        </div>
      </label>
      <label class="lf-field"><span class="lf-label">Fit / intent minimum</span>
        <div class="lf-range-row">
          <input class="lf-input" type="number" name="min_fit_score" min="0" max="100" placeholder="Fit min" value="${escapeAttr(params.get("min_fit_score") || "")}">
          <input class="lf-input" type="number" name="min_intent_score" min="0" max="100" placeholder="Intent min" value="${escapeAttr(params.get("min_intent_score") || "")}">
        </div>
      </label>
      <label class="lf-field"><span class="lf-label">Discovered from</span>
        <input class="lf-input" type="date" name="from" value="${escapeAttr(params.get("from") || "")}">
      </label>
      <label class="lf-field"><span class="lf-label">Discovered to</span>
        <input class="lf-input" type="date" name="to" value="${escapeAttr(params.get("to") || "")}">
      </label>
      <label class="lf-field"><span class="lf-label">Sort</span>
        <select class="lf-select" name="sort">${SORTS.map(([value, label]) => `<option value="${value}"${(params.get("sort") || "lead_desc") === value ? " selected" : ""}>${label}</option>`).join("")}</select>
      </label>
    </div>
    <div class="lf-filter-actions">
      <button class="lf-btn lf-btn--primary lf-btn--sm" type="submit">${icon("search", 13)} Apply filters</button>
      <button class="lf-btn lf-btn--ghost lf-btn--sm" type="button" id="lf-clear-filters">Clear all</button>
    </div>
  </form>`;
}

function accountRow(account, selected) {
  const primary = account.primary_contact_name || account.primary_contact_email;
  return `<tr class="${selected ? "is-selected" : ""}">
    <td class="lf-table-check"><input type="checkbox" data-select-account value="${escapeAttr(account.id)}"${selected ? " checked" : ""} aria-label="Select ${escapeAttr(account.name)}"></td>
    <td>
      <a class="lf-table-primary" href="/accounts/${encodeURIComponent(account.id)}">
        <span>${escapeAttr(account.name)}</span>
        <small>${escapeAttr(account.domain || account.source_url || "No website")}</small>
      </a>
    </td>
    <td><span class="lf-table-cell-main">${escapeAttr(account.category || "Uncategorised")}</span><small>${escapeAttr(account.location || "Location unknown")}</small></td>
    <td><span class="lf-score-pill lf-score-pill--${toneForScore(account.lead_score)}">${formatNumber(account.lead_score)}</span><small>Fit ${formatNumber(account.fit_score)} · Intent ${formatNumber(account.intent_score)}</small></td>
    <td>${statusBadge(account.stage)}</td>
    <td>${badge(titleCase(account.classification || "—"), account.classification === "high_priority" ? "accent" : "")}</td>
    <td><span class="lf-table-cell-main">${account.contact_count ? `${formatNumber(account.contact_count)} contact${account.contact_count === 1 ? "" : "s"}` : "No contacts"}</span><small>${escapeAttr(primary ? truncate(primary, 34) : "—")}</small></td>
    <td><span class="lf-table-cell-main">${escapeAttr(relativeTime(account.updated_at || account.created_at))}</span><small>${escapeAttr(account.source || "manual")}</small></td>
    <td class="lf-table-actions"><a class="lf-btn lf-btn--ghost lf-btn--sm" href="/accounts/${encodeURIComponent(account.id)}">Open</a></td>
  </tr>`;
}

function bulkBar(campaigns, selectedCount) {
  return `<div class="lf-bulk-bar${selectedCount ? " is-active" : ""}" id="lf-bulk-bar">
    <span class="lf-bulk-count">${formatNumber(selectedCount)} selected</span>
    <label class="lf-filter-inline"><span>Stage</span>
      <select class="lf-select lf-select--sm" id="lf-bulk-stage"><option value="">Choose stage…</option>${STAGES.map((stage) => `<option value="${stage}">${titleCase(stage)}</option>`).join("")}</select>
    </label>
    <label class="lf-filter-inline"><span>Qualification</span>
      <select class="lf-select lf-select--sm" id="lf-bulk-qualification"><option value="">Choose…</option><option value="accepted">Accepted</option><option value="rejected">Rejected</option><option value="unreviewed">Unreviewed</option><option value="needs_research">Needs research</option></select>
    </label>
    <label class="lf-filter-inline"><span>Add to campaign</span>
      <select class="lf-select lf-select--sm" id="lf-bulk-campaign"><option value="">Choose campaign…</option>${campaigns.map((campaign) => `<option value="${escapeAttr(campaign.id)}">${escapeAttr(campaign.name)}</option>`).join("")}</select>
    </label>
    <button type="button" class="lf-btn lf-btn--sm" id="lf-bulk-apply">Apply</button>
    <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" id="lf-bulk-rescore">Rescore</button>
    <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm lf-text-danger" id="lf-bulk-delete">Delete</button>
    <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" id="lf-bulk-clear">Clear selection</button>
  </div>`;
}

async function createAccount(ctx, onDone) {
  const modal = openModal({
    title: "Add account",
    body: `<form id="account-create-form" class="lf-form">
      ${formError()}
      <p class="lf-muted">Add one business manually. Duplicate domains in this workspace are merged automatically.</p>
      ${textField({ name: "name", label: "Business name", required: true, placeholder: "Acme Logistics" })}
      ${textField({ name: "website", label: "Website or domain", placeholder: "acme.co.ke" })}
      <div class="lf-row">${textField({ name: "category", label: "Industry", placeholder: "logistics" })}${textField({ name: "location", label: "Location", placeholder: "Nairobi" })}</div>
      ${textareaField({ name: "description", label: "Description", rows: 3 })}
      ${textField({ name: "source_url", label: "Evidence / source URL", placeholder: "https://…" })}
      <div class="lf-form-actions">
        <button class="lf-btn lf-btn--primary" type="submit">Add account</button>
        <button class="lf-btn lf-btn--ghost" type="button" data-close-modal>Cancel</button>
      </div>
    </form>`,
    onMount(overlay, close) {
      const form = overlay.querySelector("#account-create-form");
      overlay.querySelectorAll("[data-close-modal]").forEach((button) => button.addEventListener("click", close));
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const values = new FormData(form);
        const button = form.querySelector('button[type="submit"]');
        button.disabled = true;
        try {
          const payload = await ctx.api("/api/accounts", {
            method: "POST",
            body: Object.fromEntries(values.entries()),
          });
          close();
          await ctx.refreshShell();
          onDone?.(payload.account);
        } catch (error) {
          showFormError(form, error.message);
          button.disabled = false;
        }
      });
    },
  });
  return modal;
}

export async function renderAccounts(root, ctx) {
  const params = queryParams();
  const openNew = params.get("new") === "1";
  params.delete("new");
  const query = new URLSearchParams(params);
  if (!query.get("page")) query.set("page", "1");
  if (!query.get("page_size")) query.set("page_size", "25");
  root.innerHTML = loadingBlock("Loading accounts", 3);
  let data, facets, saved, campaigns;
  try {
    [data, facets, saved, campaigns] = await Promise.all([
      ctx.api(`/api/accounts?${query.toString()}`),
      ctx.api("/api/accounts/facets").catch(() => ({ categories: [], locations: [], sources: [] })),
      ctx.api("/api/saved-views?entity_type=accounts").catch(() => ({ saved_views: [] })),
      ctx.api("/api/campaigns").catch(() => ({ campaigns: [] })),
    ]);
  } catch (error) {
    root.innerHTML = errorBlock("Accounts could not load", error.message);
    root.querySelector("[data-retry]")?.addEventListener("click", () => renderAccounts(root, ctx), { once: true });
    return;
  }
  const selected = new Set();
  const savedViews = saved.saved_views || [];
  const campaignList = campaigns.campaigns || [];
  root.innerHTML = `
    ${pageHead({
      eyebrow: "Accounts & Results",
      title: "Accounts & Results",
      subtitle: "Every discovered business, its evidence, qualification state, contacts, and campaign relationship in one searchable database.",
      actions: `<button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" id="lf-export-accounts">${icon("download", 14)} Export CSV</button>
        <button type="button" class="lf-btn lf-btn--primary lf-btn--sm" id="lf-add-account">${icon("plus", 14)} Add Account</button>
        <a class="lf-btn lf-btn--sm" href="/discover">Discover Businesses</a>`,
      crumbs: [{ label: "Workspace", href: "/workspaces" }, { label: ctx.workspace?.name || "Workspace" }, { label: "Accounts & Results" }],
    })}
    ${workspaceLine(ctx)}
    ${savedViewMarkup(savedViews, params)}
    ${filterPanel(facets, params)}
    <div class="lf-results-summary">
      <strong>${formatNumber(data.total)} matching records</strong>
      <span>Page ${formatNumber(data.page)} of ${formatNumber(data.total_pages)} · ${formatNumber(data.page_size)} per page</span>
      <span>${data.accounts?.length ? "Server-side filtered and paginated" : "No records on this page"}</span>
    </div>
    ${bulkBar(campaignList, 0)}
    <div class="lf-table-card">
      ${data.accounts?.length ? `<div class="lf-table-scroll"><table class="lf-data-table">
        <thead><tr>
          <th class="lf-table-check"><input type="checkbox" id="lf-select-all" aria-label="Select all records on this page"></th>
          <th>Business</th><th>Industry / location</th><th>Score</th><th>Stage</th><th>Classification</th><th>Contacts</th><th>Updated</th><th></th>
        </tr></thead>
        <tbody>${data.accounts.map((account) => accountRow(account, selected.has(account.id))).join("")}</tbody>
      </table></div>` : emptyState({
        title: "No businesses match these filters",
        body: data.total === 0 && !Object.keys(Object.fromEntries(params)).filter((key) => !["page", "page_size"].includes(key)).length
          ? "Start your first discovery campaign to find potential customers."
          : "Adjust or clear the filters to see more accounts.",
        action: `<a class="lf-btn lf-btn--primary lf-btn--sm" href="/discover">Discover Businesses</a><button type="button" class="lf-btn lf-btn--sm" id="lf-clear-empty">Clear filters</button>`,
        iconName: "database",
      })}
    </div>
    ${pagination({ page: data.page, pageSize: data.page_size, totalPages: data.total_pages, total: data.total })}`;

  // Populate campaign filter after campaigns load.
  const campaignFilter = root.querySelector("#accounts-campaign-filter");
  if (campaignFilter) {
    for (const campaign of campaignList) {
      const option = document.createElement("option");
      option.value = campaign.id;
      option.textContent = campaign.name;
      option.selected = params.get("campaign_id") === campaign.id;
      campaignFilter.append(option);
    }
  }
  root.querySelector("#lf-campaign-filter-wrap")?.remove();

  const updateSelection = () => {
    const count = selected.size;
    const bar = root.querySelector("#lf-bulk-bar");
    if (bar) bar.classList.toggle("is-active", count > 0);
    const label = bar?.querySelector(".lf-bulk-count");
    if (label) label.textContent = `${formatNumber(count)} selected`;
    root.querySelectorAll("[data-select-account]").forEach((box) => {
      box.closest("tr")?.classList.toggle("is-selected", selected.has(box.value));
    });
    const all = root.querySelector("#lf-select-all");
    if (all) {
      const boxes = Array.from(root.querySelectorAll("[data-select-account]"));
      all.checked = boxes.length > 0 && boxes.every((box) => selected.has(box.value));
      all.indeterminate = boxes.some((box) => selected.has(box.value)) && !all.checked;
    }
  };

  root.querySelectorAll("[data-select-account]").forEach((box) => {
    box.addEventListener("change", () => {
      if (box.checked) selected.add(box.value);
      else selected.delete(box.value);
      updateSelection();
    });
  });
  root.querySelector("#lf-select-all")?.addEventListener("change", (event) => {
    root.querySelectorAll("[data-select-account]").forEach((box) => {
      if (event.currentTarget.checked) selected.add(box.value);
      else selected.delete(box.value);
    });
    root.querySelectorAll("[data-select-account]").forEach((box) => { box.checked = event.currentTarget.checked; });
    updateSelection();
  });

  const navigateWith = (overrides) => {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(overrides)) setParam(next, key, value);
    if (!("page" in overrides)) next.set("page", "1");
    ctx.navigate(`/accounts?${next.toString()}`);
  };

  const filterForm = root.querySelector("#accounts-filter-form");
  filterForm?.addEventListener("submit", (event) => {
    event.preventDefault();
    const values = new FormData(filterForm);
    const next = new URLSearchParams();
    for (const [key, value] of values.entries()) {
      if (String(value).trim() !== "") next.set(key, String(value));
    }
    next.set("page", "1");
    next.set("page_size", query.get("page_size") || "25");
    ctx.navigate(`/accounts?${next.toString()}`);
  });
  root.querySelector("#lf-clear-filters")?.addEventListener("click", () => ctx.navigate("/accounts"));
  root.querySelector("#lf-clear-empty")?.addEventListener("click", () => ctx.navigate("/accounts"));

  root.querySelector("[data-page-size]")?.addEventListener("change", (event) => navigateWith({ page_size: event.target.value }));
  root.querySelectorAll("[data-page]").forEach((button) => {
    button.addEventListener("click", () => navigateWith({ page: button.dataset.page }));
  });

  root.querySelector("#lf-apply-view")?.addEventListener("click", () => {
    const viewId = root.querySelector("#lf-saved-view-select")?.value;
    const view = savedViews.find((item) => item.id === viewId);
    if (!view) return;
    const next = new URLSearchParams(view.filters || {});
    if (view.sort_config?.sort) next.set("sort", view.sort_config.sort);
    next.set("page", "1");
    ctx.navigate(`/accounts?${next.toString()}`);
  });
  root.querySelector("#lf-save-view")?.addEventListener("click", async () => {
    const name = await showPrompt(
      "Name this saved view (for example, “High-value Nairobi pharmacies”):",
      { title: "Save current view", okLabel: "Save view", placeholder: "High-value Nairobi pharmacies", required: true },
    );
    if (name == null || !name.trim()) return;
    const filters = Object.fromEntries(params);
    delete filters.page;
    delete filters.page_size;
    try {
      await ctx.api("/api/saved-views", {
        method: "POST",
        body: { name: name.trim(), entity_type: "accounts", filters, sort_config: { sort: params.get("sort") || "lead_desc" } },
      });
      await renderAccounts(root, ctx);
    } catch (error) {
      showAlert(error.message);
    }
  });
  root.querySelector("#lf-saved-view-select")?.addEventListener("change", (event) => {
    const button = root.querySelector("#lf-delete-view");
    if (button) button.disabled = !event.target.value;
  });
  root.querySelector("#lf-delete-view")?.addEventListener("click", async () => {
    const viewId = root.querySelector("#lf-saved-view-select")?.value;
    if (!viewId) return;
    const confirmed = await showConfirm(
      "Delete this saved view? The accounts themselves are not affected.",
      { title: "Delete saved view", okLabel: "Delete", kind: "danger" },
    );
    if (!confirmed) return;
    try {
      await ctx.api(`/api/saved-views/${encodeURIComponent(viewId)}`, { method: "DELETE" });
      await renderAccounts(root, ctx);
    } catch (error) {
      showAlert(error.message);
    }
  });

  root.querySelector("#lf-export-accounts")?.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      const exportParams = new URLSearchParams(params);
      exportParams.delete("page");
      exportParams.delete("page_size");
      const payload = await ctx.api(`/api/accounts/export?${exportParams.toString()}`);
      downloadFile(payload.filename || "leadforge-accounts.csv", payload.csv);
    } catch (error) {
      showAlert(error.message);
    } finally {
      button.disabled = false;
    }
  });
  root.querySelector("#lf-add-account")?.addEventListener("click", () => {
    createAccount(ctx, async (account) => {
      await ctx.refreshShell();
      ctx.navigate(`/accounts/${encodeURIComponent(account.id)}`);
    });
  });

  const bulkApply = async (operation, extra = {}) => {
    if (!selected.size) return;
    try {
      const result = await ctx.api("/api/accounts/bulk", {
        method: "POST",
        body: { operation, account_ids: Array.from(selected), ...extra },
      });
      await renderAccounts(root, ctx);
      await ctx.refreshShell();
      if (result.skipped?.length) {
        showAlert(`${result.updated} updated. ${result.skipped.length} skipped because their contact is suppressed.`);
      }
    } catch (error) {
      showAlert(error.message);
    }
  };
  root.querySelector("#lf-bulk-apply")?.addEventListener("click", async () => {
    const stage = root.querySelector("#lf-bulk-stage")?.value;
    const qualification = root.querySelector("#lf-bulk-qualification")?.value;
    const campaign = root.querySelector("#lf-bulk-campaign")?.value;
    if (stage) await bulkApply("stage", { stage });
    else if (qualification) await bulkApply("qualification", { qualification_status: qualification });
    else if (campaign) await bulkApply("campaign", { campaign_id: campaign });
    else showAlert("Choose a stage, qualification, or campaign first.");
  });
  root.querySelector("#lf-bulk-rescore")?.addEventListener("click", async () => {
    if (!selected.size) return;
    try {
      await ctx.api("/api/accounts/score", { method: "POST", body: { account_ids: Array.from(selected) } });
      await renderAccounts(root, ctx);
      await ctx.refreshShell();
    } catch (error) {
      showAlert(error.message);
    }
  });
  root.querySelector("#lf-bulk-delete")?.addEventListener("click", async () => {
    if (!selected.size) return;
    const confirmed = await showConfirm(
      `Delete ${selected.size} account(s)? Related contacts and signals are removed. This cannot be undone.`,
      { title: "Delete accounts", okLabel: "Delete accounts", kind: "danger" },
    );
    if (!confirmed) return;
    await bulkApply("delete");
  });
  root.querySelector("#lf-bulk-clear")?.addEventListener("click", () => {
    selected.clear();
    root.querySelectorAll("[data-select-account]").forEach((box) => { box.checked = false; });
    updateSelection();
  });

  if (openNew) {
    createAccount(ctx, async (account) => {
      await ctx.refreshShell();
      ctx.navigate(`/accounts/${encodeURIComponent(account.id)}`);
    });
  }
  updateSelection();
}

// ── account detail ─────────────────────────────────────────────────────────

function scoreRing(account) {
  return `<div class="lf-score-ring lf-score-ring--${toneForScore(account.lead_score)}">
    <strong>${formatNumber(account.lead_score)}</strong><span>lead score</span>
    <small>Fit ${formatNumber(account.fit_score)} · Intent ${formatNumber(account.intent_score)}</small>
  </div>`;
}

function contactRows(detail) {
  const contacts = detail.contacts || [];
  if (!contacts.length) return emptyState({
    title: "No contacts yet",
    body: "Add a contact manually or run enrichment when a provider is configured.",
    iconName: "target", compact: true,
  });
  return `<div class="lf-detail-list">${contacts.map((contact) => `<article class="lf-detail-row${contact.suppressed ? " is-suppressed" : ""}">
    <div class="lf-detail-row-main">
      <div class="lf-detail-row-title">${escapeAttr(contact.name || contact.email || "Unnamed contact")}
        ${contact.is_primary ? badge("Primary", "accent") : ""}
        ${contact.suppressed ? badge("Suppressed", "danger") : ""}
        ${contact.email_status ? badge(titleCase(contact.email_status)) : ""}
      </div>
      <div class="lf-detail-row-meta">
        ${contact.role ? `<span>${escapeAttr(contact.role)}</span>` : ""}
        ${contact.email ? `<a href="mailto:${escapeAttr(contact.email)}">${escapeAttr(contact.email)}</a>` : ""}
        ${contact.phone ? `<span>${escapeAttr(contact.phone)}</span>` : ""}
      </div>
      ${contact.suppressed && contact.suppression_reason ? `<div class="lf-detail-warning">Suppression: ${escapeAttr(contact.suppression_reason)}</div>` : ""}
    </div>
    <div class="lf-detail-actions">
      ${!contact.is_primary ? `<button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-primary-contact="${escapeAttr(contact.id)}">Make primary</button>` : ""}
      ${contact.email ? `<button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-suppress-contact="${escapeAttr(contact.id)}">Suppress</button>` : ""}
      <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-delete-contact="${escapeAttr(contact.id)}">${icon("trash", 13)}</button>
    </div>
  </article>`).join("")}</div>`;
}

function signalRows(detail) {
  const signals = detail.signals || [];
  if (!signals.length) return emptyState({
    title: "No signals yet",
    body: "Signals are buying-intent evidence such as hiring, expansion, technology change, or news.",
    iconName: "spark", compact: true,
  });
  return `<div class="lf-detail-list">${signals.map((signal) => `<article class="lf-detail-row">
    <div class="lf-detail-row-main">
      <div class="lf-detail-row-title">${badge(titleCase(signal.signal_type))}<span>${escapeAttr(truncate(signal.description || signal.evidence, 180))}</span></div>
      <div class="lf-detail-row-meta"><span>${escapeAttr(formatDate(signal.observed_at))}</span><span>Confidence ${formatNumber(Math.round(Number(signal.confidence || 0) * 100))}%</span>
        ${/^https?:\/\//.test(signal.source_url || "") ? `<a href="${escapeAttr(signal.source_url)}" target="_blank" rel="noreferrer">Source ${icon("external", 11)}</a>` : ""}
      </div>
      ${signal.evidence ? `<div class="lf-detail-evidence">${escapeAttr(truncate(signal.evidence, 260))}</div>` : ""}
    </div>
    <div class="lf-detail-actions"><button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-delete-signal="${escapeAttr(signal.id)}">${icon("trash", 13)}</button></div>
  </article>`).join("")}</div>`;
}

function activityRows(detail) {
  const activities = detail.activities || [];
  if (!activities.length) return emptyState({
    title: "No activity yet", body: "Notes, stage changes, pitches, and follow-ups appear here.",
    iconName: "spark", compact: true,
  });
  return `<div class="lf-activity-list">${activities.map((activity) => `<div class="lf-activity-row">
    <span class="lf-activity-icon">${icon(activity.type === "pitch_draft" ? "send" : activity.type === "stage_change" ? "up" : "edit", 14)}</span>
    <span class="lf-activity-main"><strong>${escapeAttr(activity.subject || titleCase(activity.type))}</strong><span>${escapeAttr(truncate(activity.body || "", 140))}</span></span>
    <em>${escapeAttr(relativeTime(activity.created_at))}</em>
  </div>`).join("")}</div>`;
}

function pitchCard(detail, products) {
  const pitches = detail.pitches || [];
  const hasPitch = pitches.length > 0;
  return card({
    title: `${icon("send", 16)} Pitch drafts`,
    description: "Draft only — LeadForge never sends messages automatically. Regenerating replaces the current draft.",
    body: `<form class="lf-inline-form" id="pitch-form">
      ${formError()}
      <div class="lf-row">
        <label class="lf-field"><span class="lf-label">Style</span><select class="lf-select" name="style"><option value="product_offer">Product offer</option><option value="custom_build">Custom build</option></select></label>
        <label class="lf-field"><span class="lf-label">Product or service</span><select class="lf-select" name="product_id"><option value="">No specific product</option>${products.map((product) => `<option value="${escapeAttr(product.id)}">${escapeAttr(product.name)}</option>`).join("")}</select></label>
      </div>
      <button type="submit" class="lf-btn lf-btn--primary lf-btn--sm">${icon(hasPitch ? "refresh" : "spark", 14)} ${hasPitch ? "Regenerate draft" : "Generate draft"}</button>
    </form>
    ${pitches.length ? pitches.map((pitch) => `<article class="lf-pitch">
      <div class="lf-pitch-head">
        <strong>${escapeAttr(pitch.subject || "Pitch draft")}</strong>
        <div class="lf-pitch-head-actions">
          <span>${badge(pitch.fallback ? "Fallback" : "AI", pitch.fallback ? "warning" : "success")} ${escapeAttr(relativeTime(pitch.created_at))}</span>
          <button type="button" class="lf-pitch-copy" data-copy-pitch="${escapeAttr(pitch.id)}" title="Copy subject, email, SMS, WhatsApp, and LinkedIn">${icon("copy", 12)} Copy</button>
        </div>
      </div>
      <pre class="lf-pitch-body">${escapeAttr(pitch.email_body || "")}</pre>
      <div class="lf-pitch-variants">
        ${PITCH_CHANNELS.filter(([key]) => pitch[key]).map(([key, label]) => `<div><strong>${label}</strong><p>${escapeAttr(pitch[key])}</p></div>`).join("")}
      </div>
    </article>`).join("") : `<div class="lf-hint">No drafts yet. Generate one after reviewing the account evidence.</div>`}`,
  });
}

export async function renderAccountDetail(root, ctx, params) {
  const accountId = params.id;
  root.innerHTML = loadingBlock("Loading account", 4);
  let detail, products, campaigns;
  try {
    [detail, products, campaigns] = await Promise.all([
      ctx.api(`/api/accounts/${encodeURIComponent(accountId)}`),
      ctx.api("/api/products").catch(() => ({ products: [] })),
      ctx.api("/api/campaigns").catch(() => ({ campaigns: [] })),
    ]);
  } catch (error) {
    root.innerHTML = errorBlock("Account could not load", error.message);
    root.querySelector("[data-retry]")?.addEventListener("click", () => renderAccountDetail(root, ctx, params), { once: true });
    return;
  }
  const account = detail.account;
  const reasons = account.reasons || [];
  const campaign = (detail.campaigns || [])[0];
  root.innerHTML = `
    ${pageHead({
      eyebrow: account.category || "Account",
      title: account.name,
      subtitle: account.description || "No description has been stored for this business yet.",
      actions: `<a class="lf-btn lf-btn--ghost lf-btn--sm" href="/accounts">Back to results</a>
        <button type="button" class="lf-btn lf-btn--sm" data-action="edit-account">${icon("edit", 14)} Edit</button>
        <button type="button" class="lf-btn lf-btn--sm" data-action="rescore">${icon("refresh", 14)} Rescore</button>
        <button type="button" class="lf-btn lf-btn--primary lf-btn--sm" data-action="enrich">${icon("spark", 14)} Enrich</button>`,
      crumbs: [
        { label: "Workspace", href: "/workspaces" },
        { label: ctx.workspace?.name || "Workspace" },
        ...(campaign ? [{ label: `Campaign: ${campaign.name}`, href: `/campaigns?campaign=${encodeURIComponent(campaign.id)}` }] : []),
        { label: "Accounts", href: "/accounts" },
        { label: account.name },
      ],
    })}
    ${workspaceLine(ctx)}
    <section class="lf-account-hero">
      <div class="lf-account-hero-main">
        <div class="lf-account-hero-meta">
          ${statusBadge(account.stage)}
          ${badge(titleCase(account.classification || "—"), account.classification === "high_priority" ? "accent" : "")}
          ${badge(titleCase(account.qualification_status || "unreviewed"), account.qualification_status === "accepted" ? "success" : account.qualification_status === "rejected" ? "danger" : "")}
          ${account.domain ? `<a href="https://${escapeAttr(account.domain)}" target="_blank" rel="noreferrer">${escapeAttr(account.domain)} ${icon("external", 11)}</a>` : ""}
          ${account.location ? `<span>${escapeAttr(account.location)}</span>` : ""}
          <span>Discovered ${escapeAttr(formatDate(account.first_seen))}</span>
        </div>
        <div class="lf-account-hero-stats">
          <span><strong>${formatNumber(account.contact_count)}</strong> contacts</span>
          <span><strong>${formatNumber(account.signal_count)}</strong> signals</span>
          <span><strong>${formatNumber(account.campaign_count)}</strong> campaigns</span>
          <span><strong>${formatNumber(account.job_count)}</strong> job evidence</span>
        </div>
      </div>
      ${scoreRing(account)}
    </section>

    <div class="lf-detail-grid lf-detail-grid--v2">
      ${card({
        title: `${icon("up", 16)} Pipeline stage`,
        description: "Move the account only when the conversation genuinely changes.",
        body: `<form class="lf-inline-form" id="stage-form">${formError()}
          <div class="lf-row">
            <label class="lf-field"><span class="lf-label">Stage</span><select class="lf-select" name="stage">${STAGES.map((stage) => `<option value="${stage}"${account.stage === stage ? " selected" : ""}>${titleCase(stage)}</option>`).join("")}</select></label>
            <label class="lf-field"><span class="lf-label">Next follow-up</span><input class="lf-input" type="date" name="next_follow_up" value="${escapeAttr((account.next_follow_up || "").slice(0, 10))}"></label>
          </div>
          <label class="lf-field"><span class="lf-label">Note</span><textarea class="lf-textarea" name="note" rows="2" placeholder="What changed?"></textarea></label>
          <button class="lf-btn lf-btn--primary lf-btn--sm" type="submit">Update stage</button>
        </form>`,
      })}
      ${card({
        title: `${icon("info", 16)} Why this score`,
        description: "Deterministic reasons stored with the account.",
        body: reasons.length ? `<ul class="lf-reason-list">${reasons.map((reason) => `<li>${escapeAttr(reason)}</li>`).join("")}</ul>` : `<div class="lf-hint">Run scoring to generate reasons.</div>`,
      })}
      ${card({
        title: `${icon("target", 16)} Contacts`,
        description: "People, roles, and contactability.",
        actions: `<button type="button" class="lf-btn lf-btn--sm" data-action="add-contact">${icon("plus", 13)} Add contact</button>`,
        body: contactRows(detail),
      })}
      ${card({
        title: `${icon("spark", 16)} Signals`,
        description: "Evidence of buying intent and change.",
        actions: `<button type="button" class="lf-btn lf-btn--sm" data-action="add-signal">${icon("plus", 13)} Add signal</button>`,
        body: signalRows(detail),
      })}
    </div>
    ${pitchCard(detail, products.products || [])}
    <div class="lf-detail-grid lf-detail-grid--v2">
      ${card({
        title: `${icon("spark", 16)} Activity timeline`,
        description: "Notes, stage changes, pitches, and follow-ups.",
        actions: `<button type="button" class="lf-btn lf-btn--sm" data-action="add-note">${icon("plus", 13)} Add note</button>`,
        body: activityRows(detail),
      })}
      ${card({
        title: `${icon("send", 16)} Campaigns`,
        description: "Where this account is being worked.",
        body: (detail.campaigns || []).length ? `<div class="lf-detail-list">${detail.campaigns.map((item) => `<a class="lf-detail-row" href="/campaigns?campaign=${encodeURIComponent(item.id)}"><div class="lf-detail-row-main"><div class="lf-detail-row-title">${escapeAttr(item.name)} ${statusBadge(item.status)}</div><div class="lf-detail-row-meta"><span>Added ${escapeAttr(formatDate(item.added_at))}</span></div></div></a>`).join("")}</div>` : emptyState({ title: "No campaigns", body: "Add this account to a campaign from the results page.", iconName: "send", compact: true }),
      })}
      ${card({
        title: `${icon("database", 16)} Research & review history`,
        description: "Evidence that produced this account.",
        body: (detail.review_history || []).length ? `<div class="lf-detail-list">${detail.review_history.map((item) => `<div class="lf-detail-row"><div class="lf-detail-row-main"><div class="lf-detail-row-title">${statusBadge(item.status)} <span>${escapeAttr(formatDate(item.created_at))}</span></div><div class="lf-detail-row-meta"><span>Confidence ${formatNumber(Math.round(Number(item.confidence || 0) * 100))}%</span><span>Lead score ${formatNumber(item.lead_score)}</span>${item.rejection_reason ? `<span>${escapeAttr(item.rejection_reason)}</span>` : ""}</div></div></div>`).join("")}</div>` : `<div class="lf-hint">No research review history is linked to this account.</div>`,
      })}
      ${card({
        title: `${icon("database", 16)} Job evidence`,
        description: "Legacy job records linked during migration.",
        body: (detail.jobs || []).length ? `<div class="lf-detail-list">${detail.jobs.map((job) => `<article class="lf-detail-row"><div class="lf-detail-row-main"><div class="lf-detail-row-title">${escapeAttr(job.title || "Job record")}</div><div class="lf-detail-row-meta"><span>${escapeAttr(job.company || "")}</span><span>${escapeAttr(job.location || "")}</span><span>Score ${formatNumber(job.score)}</span></div></div></article>`).join("")}</div>` : `<div class="lf-hint">No linked job evidence. This account may have been discovered directly.</div>`,
      })}
    </div>`;

  const reload = () => renderAccountDetail(root, ctx, params);
  const action = async (promise, success) => {
    try {
      await promise;
      toast(success, "success");
      await reload();
      await ctx.refreshShell();
      return true;
    } catch (error) {
      toast(error.message || "Action failed.", "danger");
      return false;
    }
  };

  root.querySelector('[data-action="rescore"]')?.addEventListener("click", (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    action(ctx.api(`/api/accounts/${encodeURIComponent(accountId)}/score`, { method: "POST", body: {} }), "Score recalculated.");
  });
  root.querySelector('[data-action="enrich"]')?.addEventListener("click", async () => {
    const confirmed = await showConfirm(
      "Run enrichment? This may call configured AI and search providers.",
      { title: "Run enrichment", okLabel: "Run enrichment" },
    );
    if (!confirmed) return;
    action(ctx.api(`/api/accounts/${encodeURIComponent(accountId)}/enrich`, { method: "POST", body: {}, timeout: 90000 }), "Enrichment complete.");
  });

  const stageForm = root.querySelector("#stage-form");
  stageForm?.addEventListener("submit", (event) => {
    event.preventDefault();
    const values = new FormData(stageForm);
    action(ctx.api(`/api/accounts/${encodeURIComponent(accountId)}/stage`, {
      method: "POST",
      body: { stage: values.get("stage"), note: values.get("note"), next_follow_up: values.get("next_follow_up") },
    }), "Stage updated.");
  });

  root.querySelector('[data-action="add-contact"]')?.addEventListener("click", () => {
    const modal = openModal({
      title: "Add contact",
      body: `<form class="lf-form" id="detail-contact-form">${formError()}
        <div class="lf-row">${textField({ name: "name", label: "Name" })}${textField({ name: "role", label: "Role" })}</div>
        <div class="lf-row">${textField({ name: "email", label: "Email", type: "email" })}${textField({ name: "phone", label: "Phone" })}</div>
        ${textField({ name: "linkedin_url", label: "LinkedIn URL" })}
        <label class="lf-check"><input type="checkbox" name="is_primary"><span>Primary contact</span></label>
        <div class="lf-form-actions"><button class="lf-btn lf-btn--primary" type="submit">Add contact</button><button class="lf-btn lf-btn--ghost" type="button" data-close-modal>Cancel</button></div>
      </form>`,
      onMount(overlay, close) {
        overlay.querySelectorAll("[data-close-modal]").forEach((button) => button.addEventListener("click", close));
        const form = overlay.querySelector("#detail-contact-form");
        form.addEventListener("submit", async (event) => {
          event.preventDefault();
          const values = new FormData(form);
          try {
            await ctx.api(`/api/accounts/${encodeURIComponent(accountId)}/contacts`, {
              method: "POST",
              body: { name: values.get("name"), role: values.get("role"), email: values.get("email"), phone: values.get("phone"), linkedin_url: values.get("linkedin_url"), is_primary: values.get("is_primary") === "on" },
            });
            close();
            toast("Contact added.", "success");
            await reload();
          } catch (error) {
            showFormError(form, error.message);
          }
        });
      },
    });
  });

  root.querySelector('[data-action="add-signal"]')?.addEventListener("click", () => {
    openModal({
      title: "Add signal",
      body: `<form class="lf-form" id="detail-signal-form">${formError()}
        <div class="lf-row">
          <label class="lf-field"><span class="lf-label">Type</span><select class="lf-select" name="signal_type">${["hiring", "expansion", "technology", "news", "procurement", "operational", "other"].map((type) => `<option value="${type}">${titleCase(type)}</option>`).join("")}</select></label>
          ${textField({ name: "observed_at", label: "Observed at", type: "date" })}
        </div>
        ${textareaField({ name: "description", label: "Description", rows: 2 })}
        ${textareaField({ name: "evidence", label: "Evidence", rows: 2 })}
        ${textField({ name: "source_url", label: "Source URL", placeholder: "https://…" })}
        <div class="lf-form-actions"><button class="lf-btn lf-btn--primary" type="submit">Add signal</button><button class="lf-btn lf-btn--ghost" type="button" data-close-modal>Cancel</button></div>
      </form>`,
      onMount(overlay, close) {
        overlay.querySelectorAll("[data-close-modal]").forEach((button) => button.addEventListener("click", close));
        const form = overlay.querySelector("#detail-signal-form");
        form.addEventListener("submit", async (event) => {
          event.preventDefault();
          const values = new FormData(form);
          try {
            await ctx.api(`/api/accounts/${encodeURIComponent(accountId)}/signals`, { method: "POST", body: Object.fromEntries(values.entries()) });
            close();
            toast("Signal added.", "success");
            await reload();
          } catch (error) {
            showFormError(form, error.message);
          }
        });
      },
    });
  });

  root.querySelector('[data-action="add-note"]')?.addEventListener("click", () => {
    openModal({
      title: "Add note",
      body: `<form class="lf-form" id="detail-note-form">${formError()}
        ${textField({ name: "subject", label: "Subject", required: true })}
        ${textareaField({ name: "body", label: "Note", rows: 4 })}
        <div class="lf-form-actions"><button class="lf-btn lf-btn--primary" type="submit">Add note</button><button class="lf-btn lf-btn--ghost" type="button" data-close-modal>Cancel</button></div>
      </form>`,
      onMount(overlay, close) {
        overlay.querySelectorAll("[data-close-modal]").forEach((button) => button.addEventListener("click", close));
        const form = overlay.querySelector("#detail-note-form");
        form.addEventListener("submit", async (event) => {
          event.preventDefault();
          const values = new FormData(form);
          try {
            await ctx.api(`/api/accounts/${encodeURIComponent(accountId)}/activities`, { method: "POST", body: { type: "note", subject: values.get("subject"), body: values.get("body") } });
            close();
            toast("Note added.", "success");
            await reload();
          } catch (error) {
            showFormError(form, error.message);
          }
        });
      },
    });
  });

  root.querySelector('[data-action="edit-account"]')?.addEventListener("click", () => {
    openModal({
      title: "Edit account",
      body: `<form class="lf-form" id="detail-edit-form">${formError()}
        ${textField({ name: "name", label: "Business name", value: account.name, required: true })}
        ${textField({ name: "domain", label: "Domain", value: account.domain })}
        <div class="lf-row">${textField({ name: "category", label: "Industry", value: account.category })}${textField({ name: "location", label: "Location", value: account.location })}</div>
        ${textareaField({ name: "description", label: "Description", value: account.description, rows: 3 })}
        ${textareaField({ name: "notes", label: "Private notes", value: account.notes || "", rows: 3 })}
        <label class="lf-field"><span class="lf-label">Qualification</span><select class="lf-select" name="qualification_status">${["unreviewed", "accepted", "rejected", "needs_research"].map((status) => `<option value="${status}"${account.qualification_status === status ? " selected" : ""}>${titleCase(status)}</option>`).join("")}</select></label>
        <div class="lf-form-actions"><button class="lf-btn lf-btn--primary" type="submit">Save changes</button><button class="lf-btn lf-btn--ghost" type="button" data-close-modal>Cancel</button></div>
      </form>`,
      onMount(overlay, close) {
        overlay.querySelectorAll("[data-close-modal]").forEach((button) => button.addEventListener("click", close));
        const form = overlay.querySelector("#detail-edit-form");
        form.addEventListener("submit", async (event) => {
          event.preventDefault();
          const values = new FormData(form);
          try {
            await ctx.api(`/api/accounts/${encodeURIComponent(accountId)}`, { method: "PUT", body: Object.fromEntries(values.entries()) });
            close();
            toast("Account updated.", "success");
            await reload();
          } catch (error) {
            showFormError(form, error.message);
          }
        });
      },
    });
  });

  const pitchForm = root.querySelector("#pitch-form");
  pitchForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = new FormData(pitchForm);
    const button = pitchForm.querySelector('button[type="submit"]');
    const original = button?.innerHTML;
    const hasPitch = (detail.pitches || []).length > 0;
    if (button) {
      button.disabled = true;
      button.textContent = hasPitch ? "Regenerating…" : "Generating…";
    }
    const saved = await action(ctx.api(`/api/accounts/${encodeURIComponent(accountId)}/pitch`, { method: "POST", body: { style: values.get("style"), product_id: values.get("product_id") }, timeout: 90000 }), hasPitch ? "Pitch draft regenerated." : "Pitch draft generated.");
    if (!saved && button?.isConnected) {
      button.disabled = false;
      button.innerHTML = original;
    }
  });

  root.querySelectorAll("[data-copy-pitch]").forEach((button) => {
    button.addEventListener("click", async () => {
      const pitch = (detail.pitches || []).find((item) => item.id === button.dataset.copyPitch);
      if (!pitch) return;
      const copied = await copyText(pitchCopyText(pitch));
      if (!copied) {
        showAlert("Could not copy this pitch. Select the text and copy it manually.");
        return;
      }
      const original = button.dataset.copyLabel || button.innerHTML;
      button.dataset.copyLabel = original;
      button.innerHTML = `${icon("check", 12)} Copied`;
      button.classList.add("is-copied");
      toast("Pitch copied to clipboard.", "success");
      window.clearTimeout(button._copyTimer);
      button._copyTimer = window.setTimeout(() => {
        if (!button.isConnected) return;
        button.innerHTML = original;
        button.classList.remove("is-copied");
      }, 1800);
    });
  });

  root.querySelectorAll("[data-primary-contact]").forEach((button) => {
    button.addEventListener("click", () => action(ctx.api(`/api/contacts/${encodeURIComponent(button.dataset.primaryContact)}`, { method: "PUT", body: { is_primary: true } }), "Primary contact updated."));
  });
  root.querySelectorAll("[data-delete-contact]").forEach((button) => {
    button.addEventListener("click", async () => {
      const confirmed = await showConfirm("Delete this contact?", {
        title: "Delete contact", okLabel: "Delete", kind: "danger",
      });
      if (!confirmed) return;
      action(ctx.api(`/api/contacts/${encodeURIComponent(button.dataset.deleteContact)}`, { method: "DELETE" }), "Contact deleted.");
    });
  });
  root.querySelectorAll("[data-suppress-contact]").forEach((button) => {
    button.addEventListener("click", async () => {
      const contact = (detail.contacts || []).find((item) => item.id === button.dataset.suppressContact);
      if (!contact?.email) return;
      const confirmed = await showConfirm(`Suppress ${contact.email}?`, {
        title: "Suppress contact", okLabel: "Suppress",
      });
      if (!confirmed) return;
      action(ctx.api("/api/suppressions", { method: "POST", body: { email: contact.email, reason: "Suppressed from account detail" } }), "Contact suppressed.");
    });
  });
  root.querySelectorAll("[data-delete-signal]").forEach((button) => {
    button.addEventListener("click", async () => {
      const confirmed = await showConfirm("Delete this signal?", {
        title: "Delete signal", okLabel: "Delete", kind: "danger",
      });
      if (!confirmed) return;
      action(ctx.api(`/api/signals/${encodeURIComponent(button.dataset.deleteSignal)}`, { method: "DELETE" }), "Signal deleted.");
    });
  });
}
