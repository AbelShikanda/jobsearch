/* Guided business discovery and campaign research launcher. */
import { icon } from "../../lib/dom.js";
import { formatNumber, relativeTime, titleCase } from "../../lib/format.js";
import {
  badge, card, emptyState, errorBlock, formError, loadingBlock, pageHead,
  showFormError, statusBadge, textField, textareaField, workspaceLine,
} from "./shared.js";
import { showAlert } from "../../lib/alert.js";

const PROVIDERS = [
  ["openai", "OpenAI research", "Reasoned business discovery with evidence URLs."],
  ["opencode", "OpenCode research", "Uses the OpenCode plan selected in AI Configuration (pay-as-you-go or Go)."],
  ["serper", "Serper web search", "Public search results and business websites."],
  ["brightdata", "Bright Data Maps", "Local business listings and map records."],
  ["google_places", "Google Places", "Places listings where configured."],
  ["csv", "CSV / manual evidence", "Local records only; no network call."],
];

const STAGES = [
  ["research_initiated", "Research initiated"],
  ["searching_sources", "Searching configured sources"],
  ["ai_research", "AI provider researching"],
  ["businesses_identified", "Businesses identified"],
  ["duplicates_removed", "Duplicate records checked"],
  ["websites_investigated", "Websites and evidence investigated"],
  ["contacts_discovered", "Contacts and signals extracted"],
  ["scoring_completed", "Qualification and scoring completed"],
  ["awaiting_review", "Results awaiting review"],
];

function providerStatus(settings, key) {
  if (key === "opencode") {
    return Boolean(
      settings?.providers?.opencode?.configured
      || settings?.providers?.opencode_go?.configured
    );
  }
  const provider = settings?.providers?.[key];
  return Boolean(provider?.configured);
}

function progressPanel(job) {
  const status = job?.status || "queued";
  const config = job?.config || {};
  const activeStage = job?.stage || "queued";
  const currentIndex = STAGES.findIndex(([key]) => key === activeStage);
  return card({
    title: `${icon("spark", 16)} Live research progress`,
    description: `Campaign: ${job.campaign_name || job.name} · workspace isolated`,
    actions: `${statusBadge(status)}
      ${["running", "queued"].includes(status) ? `<button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-job-action="pause">Pause</button>` : ""}
      ${status === "paused" ? `<button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-job-action="resume">Resume</button>` : ""}
      ${!["completed", "failed", "cancelled"].includes(status) ? `<button type="button" class="lf-btn lf-btn--ghost lf-btn--sm lf-text-danger" data-job-action="cancel">Cancel</button>` : ""}`,
    body: `<div class="lf-research-progress">
      <div class="lf-progress-track"><span style="width:${Math.max(2, Number(job.progress || 0))}%"></span></div>
      <div class="lf-research-meta">
        <strong>${Math.round(Number(job.progress || 0))}%</strong>
        <span>${escapeText(job.stage_label || titleCase(status))}</span>
        ${job.provider ? `<span>Provider: ${escapeText(job.provider)}</span>` : ""}
        <span>${formatNumber(job.total_found || 0)} found</span>
        <span>${formatNumber(job.created_count || 0)} awaiting review</span>
        <span>${formatNumber(job.duplicate_count || 0)} duplicates</span>
      </div>
      <ol class="lf-stage-checklist">
        ${STAGES.map(([key, label], index) => {
          const done = currentIndex > index || status === "completed";
          const current = activeStage === key;
          return `<li class="${done ? "is-done" : ""}${current ? " is-current" : ""}">
            <span class="lf-stage-dot">${done ? icon("check", 11) : index + 1}</span>
            <span>${escapeText(label)}</span>
          </li>`;
        }).join("")}
      </ol>
      ${job.error ? `<div class="lf-inline-note lf-inline-note--warning"><strong>Provider / research notes:</strong> ${escapeText(job.error)}</div>` : ""}
      ${status === "completed" ? `<div class="lf-research-result">
        <div><strong>Results are ready for review.</strong><span>Nothing is promoted to Accounts & Results until you accept it.</span></div>
        <div class="lf-actions">
          <a class="lf-btn lf-btn--primary lf-btn--sm" href="/review?job=${encodeURIComponent(job.id)}">Review ${formatNumber(job.created_count || 0)} findings</a>
          <a class="lf-btn lf-btn--ghost lf-btn--sm" href="/intelligence?job=${encodeURIComponent(job.id)}">Open research details</a>
        </div>
      </div>` : ""}
      ${["failed", "cancelled"].includes(status) ? `<div class="lf-inline-note lf-inline-note--warning"><strong>${titleCase(status)}.</strong> ${escapeText(job.error || "No results were produced.")} Check <a href="/settings?section=ai-config">AI Configuration</a> and <a href="/sources">Research Sources</a>, then try again.</div>` : ""}
      <div class="lf-hint">Keyword context: ${escapeText(config.keywords || "none")} · Sources: ${escapeText((config.providers || []).join(", ") || "workspace defaults")}</div>
    </div>`,
    className: "lf-span-2",
  });
}

function escapeText(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function renderJob(container, ctx, job) {
  const panel = container.querySelector("#lf-research-panel");
  if (!panel) return;
  panel.innerHTML = progressPanel(job);
  const campaign = job.campaign_id
    ? `<a class="lf-btn lf-btn--ghost lf-btn--sm" href="/campaigns?campaign=${encodeURIComponent(job.campaign_id)}">View campaign</a>`
    : "";
  panel.querySelectorAll("[data-job-action]").forEach((button) => {
    button.addEventListener("click", async () => {
      const action = button.dataset.jobAction;
      const endpoint = `/api/research/jobs/${encodeURIComponent(job.id)}/${action}`;
      button.disabled = true;
      try {
        const payload = await ctx.api(endpoint, { method: "POST", body: {} });
        renderJob(container, ctx, { ...job, ...payload.job });
      } catch (error) {
        button.disabled = false;
        showAlert(error.message);
      }
    });
  });
  // Poll while the job is active.
  window.clearTimeout(container._lfPoll);
  if (["queued", "running", "paused"].includes(job.status)) {
    container._lfPoll = window.setTimeout(async () => {
      try {
        const payload = await ctx.api(`/api/research/jobs/${encodeURIComponent(job.id)}`);
        renderJob(container, ctx, payload.job);
      } catch (error) {
        /* Keep the last known progress visible. */
      }
    }, job.status === "paused" ? 3500 : 1400);
  }
}

export async function renderDiscover(root, ctx) {
  root.innerHTML = loadingBlock("Loading discovery setup", 3);
  let icps, settingsPayload, campaignsPayload, jobsPayload;
  try {
    [icps, settingsPayload, campaignsPayload, jobsPayload] = await Promise.all([
      ctx.api("/api/icps"),
      ctx.api("/api/settings/global"),
      ctx.api("/api/campaigns").catch(() => ({ campaigns: [] })),
      ctx.api("/api/research/jobs").catch(() => ({ jobs: [] })),
    ]);
  } catch (error) {
    root.innerHTML = errorBlock("Discovery setup could not load", error.message);
    root.querySelector("[data-retry]")?.addEventListener("click", () => renderDiscover(root, ctx), { once: true });
    return;
  }
  const profiles = icps.icps || [];
  const settings = settingsPayload;
  const campaignParam = new URLSearchParams(window.location.search).get("campaign") || "";
  const selectedCampaign = (campaignsPayload.campaigns || []).find(
    (campaign) => campaign.id === campaignParam,
  );
  const defaultIcp = profiles.find((item) => item.is_default) || profiles[0];
  const configured = PROVIDERS.filter(([key]) => key === "csv" || providerStatus(settings, key));
  const enabledSources = new Set(settings?.settings?.fallback_chain || []);
  const jobs = jobsPayload.jobs || [];
  const activeJob = jobs.find((job) => ["queued", "running", "paused"].includes(job.status));
  const recentTerminal = jobs.find((job) => {
    if (!["completed", "failed", "cancelled"].includes(job.status)) return false;
    const created = Date.parse(job.created_at || "");
    if (!Number.isFinite(created)) return false;
    const age = Date.now() - created;
    if (job.status === "completed") {
      return age < 2 * 60 * 60 * 1000 && Number(job.created_count || 0) > 0;
    }
    return age < 10 * 60 * 1000;
  });
  const panelJob = activeJob || recentTerminal || null;
  const defaultLocation = ctx.workspace?.default_location || "";

  root.innerHTML = `
    ${pageHead({
      eyebrow: "Acquisition",
      title: "Discover Businesses",
      subtitle: "Define who you want to find. LeadForge researches permitted sources, extracts structured evidence, matches it to your workspace capabilities, and places findings in review before anything enters Accounts & Results.",
      actions: `<span class="lf-badge lf-badge--accent">${escapeText(ctx.workspace?.name || "Workspace")}</span>
        <a class="lf-btn lf-btn--ghost lf-btn--sm" href="/campaigns">All campaigns</a>`,
      crumbs: [{ label: "Workspace", href: "/workspaces" }, { label: ctx.workspace?.name || "Workspace" }, { label: "Discover Businesses" }],
    })}
    ${workspaceLine(ctx)}
    ${profiles.length ? "" : `<div class="lf-inline-note lf-inline-note--warning">
      <strong>No ICP yet.</strong> Create an Ideal Customer Profile first so discovery knows which industries and locations matter. <a href="/icps?new=1">Create an ICP</a>
    </div>`}
    <div class="lf-discover-grid">
      <form class="lf-card lf-discover-form" id="discover-form">
        <div class="lf-card-head"><div><div class="lf-card-title">${icon("search", 16)} Guided discovery</div><div class="lf-card-desc">The campaign, research job, and review queue stay in this workspace.</div></div></div>
        <div class="lf-card-body">
          ${formError()}
          ${selectedCampaign ? `<div class="lf-inline-note"><strong>Adding research to campaign: ${escapeText(selectedCampaign.name)}</strong><br>This run stays in the active workspace and uses the campaign’s ICP and selected providers.</div>` : ""}
          <input type="hidden" name="campaign_id" value="${escapeText(campaignParam)}">
          <div class="lf-form-section">
            <div class="lf-form-section-title">1. Workspace and ICP</div>
            <div class="lf-row">
              <label class="lf-field"><span class="lf-label">Workspace</span>
                <select class="lf-select" id="discover-workspace">${(ctx.workspaces || []).filter((workspace) => !workspace.archived).map((workspace) => `<option value="${escapeText(workspace.id)}"${workspace.id === ctx.workspace?.id ? " selected" : ""}>${escapeText(workspace.name)}</option>`).join("")}</select>
              </label>
              <label class="lf-field"><span class="lf-label">Ideal Customer Profile</span>
                <select class="lf-select" name="icp_id" id="discover-icp">
                  <option value="">No ICP / free search</option>
                  ${profiles.map((icp) => `<option value="${escapeText(icp.id)}"${defaultIcp?.id === icp.id ? " selected" : ""}>${escapeText(icp.name)}${icp.is_default ? " (default)" : ""}</option>`).join("")}
                </select>
              </label>
            </div>
          </div>
          <div class="lf-form-section">
            <div class="lf-form-section-title">2. What to find</div>
            <div class="lf-row">
              ${textField({ name: "name", label: "Campaign name", placeholder: "Nairobi software prospects" })}
              ${textField({ name: "limit", label: "Desired number of businesses", type: "number", value: "10", min: 1, max: 50, required: true })}
            </div>
            <div class="lf-row">
              ${textField({ name: "category", label: "Business category / industry", placeholder: "software companies, logistics, pharmacies…", hint: "Examples: “custom software agencies”, “private clinics”." })}
              ${textField({ name: "location", label: "Geographic location", value: defaultLocation, placeholder: "Nairobi, Kenya" })}
            </div>
            ${textField({ name: "keywords", label: "Search keywords", placeholder: "web applications, automation, cloud migration" })}
            ${textareaField({ name: "signals", label: "Buying signals to prioritise", rows: 2, placeholder: "hiring developers, opening a new branch, digital transformation" })}
            ${textareaField({ name: "exclusions", label: "Exclusion criteria", rows: 2, placeholder: "recruitment agencies, companies outside Kenya, competitors" })}
          </div>
          <div class="lf-form-section">
            <div class="lf-form-section-title">3. Research sources</div>
            <div class="lf-checkbox-grid">
              ${PROVIDERS.map(([key, label, description]) => {
                const isConfigured = key === "csv" || providerStatus(settings, key);
                const isAi = key === "openai" || key === "opencode";
                const isEnabled = key === "csv" ? enabledSources.has("csv") : enabledSources.has(key);
                const checked = isConfigured && (isAi || isEnabled);
                return `<label class="lf-check-card${isConfigured ? "" : " is-missing"}">
                  <input type="checkbox" name="providers" value="${key}"${checked ? " checked" : ""} ${isConfigured ? "" : "disabled"}>
                  <span><strong>${escapeText(label)}</strong><small>${escapeText(description)}</small></span>
                  ${isConfigured ? badge(isAi ? "Ready" : (isEnabled ? "Enabled" : "Not in fallback"), (isAi || isEnabled) ? "success" : "") : badge("Not configured", "warning")}
                </label>`;
              }).join("")}
            </div>
            <div class="lf-hint">This list is per run. Toggle the defaults on <a href="/sources">Research Sources</a>; add or remove credentials in <a href="/settings?section=ai-config">AI Configuration</a> and <a href="/settings?section=discovery">Discovery Sources</a>. CSV is always available for manual evidence.</div>
            ${enabledSources.size === 0 ? `<div class="lf-inline-note lf-inline-note--warning"><strong>No fallback sources enabled.</strong> AI-only runs are valid, but add a web-search source on <a href="/sources">Research Sources</a> if you want a backup when the AI provider is slow or unavailable.</div>` : ""}
          </div>
          <details class="lf-advanced">
            <summary>Advanced configuration</summary>
            <div class="lf-form-section">
              <div class="lf-row">
                ${textField({ name: "per_source_limit", label: "Raw results per source", type: "number", value: "20", min: 5, max: 100, hint: "The final count is still capped by the desired number above." })}
              </div>
              <p class="lf-hint">Research runs in the background. You can pause or cancel from the progress panel. Duplicate businesses are preserved as review metadata rather than silently discarded.</p>
            </div>
          </details>
          <div class="lf-discover-submit">
            <div class="lf-hint">${configured.length - 1 === 0 ? "No external source is configured. Add an OpenAI, OpenCode, Serper, Bright Data, or Google Places key for live research." : `${configured.length - 1} external source(s) configured.`}</div>
            <button type="submit" class="lf-btn lf-btn--primary" ${profiles.length ? "" : "disabled"}>${icon("search", 15)} Run Discovery</button>
          </div>
        </div>
      </form>
      <div id="lf-research-panel" class="lf-span-2"></div>
    </div>`;

  const panel = root.querySelector("#lf-research-panel");
  if (panel) {
    if (panelJob) {
      // Reattach to the persisted server-side job after navigation or reload.
      renderJob(root, ctx, panelJob);
    } else {
      panel.innerHTML = card({
        title: `${icon("info", 16)} Before you run`,
        description: "A clear path from research to revenue.",
        body: `<ol class="lf-number-list">
          <li>The campaign is created in the active workspace with the selected ICP.</li>
          <li>Research runs in the background and records each stage honestly.</li>
          <li>Extracted businesses are deduplicated and scored against this workspace.</li>
          <li>Matching skills, products, and knowledge excerpts explain the fit.</li>
          <li>Findings wait in Review & Processing. Only accepted findings enter Accounts & Results.</li>
        </ol>
        <div class="lf-inline-note">Live progress, provider errors, pause, resume, and cancel controls appear here once research starts, and remain visible when you return to this page.</div>`,
      });
    }
  }

  const form = root.querySelector("#discover-form");
  const workspaceSelect = root.querySelector("#discover-workspace");
  workspaceSelect?.addEventListener("change", async () => {
    if (workspaceSelect.value && workspaceSelect.value !== ctx.workspace?.id) {
      await ctx.switchWorkspace(workspaceSelect.value);
    }
  });
  const icpSelect = root.querySelector("#discover-icp");
  const syncIcp = () => {
    const icp = profiles.find((item) => item.id === icpSelect.value);
    if (!icp) return;
    const category = root.querySelector('[name="category"]');
    const location = root.querySelector('[name="location"]');
    if (category && !category.value) category.value = (icp.categories || [])[0] || "";
    if (location && !location.value) location.value = (icp.locations || [])[0] || ctx.workspace?.default_location || "";
    const signals = root.querySelector('[name="signals"]');
    if (signals && !signals.value) signals.value = (icp.signals || []).join(", ");
    const exclusions = root.querySelector('[name="exclusions"]');
    if (exclusions && !exclusions.value) exclusions.value = (icp.disqualifiers || []).join(", ");
  };
  if (selectedCampaign) {
    if (selectedCampaign.icp_id && profiles.some((item) => item.id === selectedCampaign.icp_id)) {
      icpSelect.value = selectedCampaign.icp_id;
    }
    const config = selectedCampaign.config || {};
    const nameInput = root.querySelector('[name="name"]');
    if (nameInput) nameInput.value = `${selectedCampaign.name}`;
    const categoryInput = root.querySelector('[name="category"]');
    const locationInput = root.querySelector('[name="location"]');
    const keywordsInput = root.querySelector('[name="keywords"]');
    if (categoryInput && !categoryInput.value) categoryInput.value = config.category || "";
    if (locationInput && !locationInput.value) locationInput.value = config.location || "";
    if (keywordsInput && !keywordsInput.value) keywordsInput.value = config.keywords || "";
    if (Array.isArray(selectedCampaign.providers) && selectedCampaign.providers.length) {
      root.querySelectorAll('[name="providers"]').forEach((checkbox) => {
        checkbox.checked = selectedCampaign.providers.includes(checkbox.value);
      });
    }
  }
  const requestedIcp = new URLSearchParams(window.location.search).get("icp");
  if (requestedIcp && profiles.some((item) => item.id === requestedIcp)) {
    icpSelect.value = requestedIcp;
  }
  icpSelect?.addEventListener("change", syncIcp);
  syncIcp();

  form?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = new FormData(form);
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    const providers = values.getAll("providers").map(String);
    try {
      const payload = await ctx.api("/api/discovery/start", {
        method: "POST",
        body: {
          name: values.get("name"),
          campaign_id: values.get("campaign_id"),
          icp_id: values.get("icp_id"),
          category: values.get("category"),
          location: values.get("location"),
          keywords: values.get("keywords"),
          signals: values.get("signals"),
          exclusions: values.get("exclusions"),
          limit: values.get("limit"),
          providers,
        },
      });
      renderJob(root, ctx, payload.job);
      await ctx.refreshShell();
    } catch (error) {
      showFormError(form, error.message);
    } finally {
      button.disabled = false;
    }
  });
}
