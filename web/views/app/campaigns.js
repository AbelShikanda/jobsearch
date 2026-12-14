/* Campaign management and discovery association. */
import { icon } from "../../lib/dom.js";
import { formatDate, formatNumber, relativeTime, titleCase } from "../../lib/format.js";
import {
  badge, card, emptyState, errorBlock, formError, loadingBlock, openModal,
  pageHead, queryParams, showFormError, statusBadge, textField, textareaField,
  titleCase as tc, workspaceLine,
} from "./shared.js";
import { showAlert, showConfirm } from "../../lib/alert.js";

const STATUSES = ["draft", "running", "paused", "completed", "failed", "cancelled"];
const PROVIDERS = ["openai", "opencode", "serper", "brightdata", "google_places", "csv"];

const PROVIDER_LABELS = {
  openai: "OpenAI research",
  opencode: "OpenCode research",
  opencode_go: "OpenCode Go research",
  serper: "Serper web search",
  brightdata: "Bright Data",
  google_places: "Google Places",
  csv: "CSV / manual",
};

function providerLabel(provider) {
  return PROVIDER_LABELS[provider] || titleCase(provider);
}

function clearCampaignQuery() {
  window.history.replaceState({}, "", "/campaigns");
}

function campaignRow(campaign) {
  return `<tr>
    <td><a class="lf-table-primary" href="/campaigns?campaign=${encodeURIComponent(campaign.id)}"><span>${escapeText(campaign.name)}</span><small>${escapeText(campaign.icp_name || "No ICP")}</small></a></td>
    <td>${statusBadge(campaign.status)}</td>
    <td><span class="lf-table-cell-main">${formatNumber(campaign.target_count || 0)} target</span><small>${formatNumber(campaign.account_count || 0)} accounts</small></td>
    <td><span class="lf-table-cell-main">${formatNumber(campaign.qualified_count || 0)} qualified</span><small>${formatNumber(campaign.review_count || 0)} awaiting review</small></td>
    <td><span class="lf-table-cell-main">${escapeText(relativeTime(campaign.updated_at || campaign.created_at))}</span><small>${escapeText(formatDate(campaign.created_at))}</small></td>
    <td class="lf-table-actions">
      <a class="lf-btn lf-btn--ghost lf-btn--sm" href="/discover?campaign=${encodeURIComponent(campaign.id)}">Run discovery</a>
      <a class="lf-btn lf-btn--ghost lf-btn--sm" href="/accounts?campaign_id=${encodeURIComponent(campaign.id)}">Results</a>
      <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-edit-campaign="${escapeText(campaign.id)}">Edit</button>
      <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-delete-campaign="${escapeText(campaign.id)}">${icon("trash", 13)}</button>
    </td>
  </tr>`;
}

function escapeText(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function campaignForm(campaign, icps) {
  const data = campaign || {};
  return `<form class="lf-form" id="campaign-form">${formError()}
    ${textField({ name: "name", label: "Campaign name", value: data.name || "", required: true, placeholder: "Nairobi software prospects" })}
    <label class="lf-field"><span class="lf-label">Ideal Customer Profile</span>
      <select class="lf-select" name="icp_id"><option value="">No ICP</option>${icps.map((icp) => `<option value="${escapeText(icp.id)}"${data.icp_id === icp.id ? " selected" : ""}>${escapeText(icp.name)}</option>`).join("")}</select>
    </label>
    <div class="lf-row">
      ${textField({ name: "target_count", label: "Desired businesses", type: "number", value: data.target_count || 10, min: 1, max: 500 })}
      <label class="lf-field"><span class="lf-label">Status</span>
        <select class="lf-select" name="status">${STATUSES.map((status) => `<option value="${status}"${(data.status || "draft") === status ? " selected" : ""}>${titleCase(status)}</option>`).join("")}</select>
      </label>
    </div>
    <fieldset class="lf-fieldset"><legend>Research sources</legend>
      <div class="lf-checkbox-row">${PROVIDERS.map((provider) => `<label class="lf-check"><input type="checkbox" name="providers" value="${provider}"${(data.providers || []).includes(provider) ? " checked" : ""}><span>${escapeText(providerLabel(provider))}</span></label>`).join("")}</div>
    </fieldset>
    ${textareaField({ name: "notes", label: "Internal notes", value: data.config?.notes || "", rows: 2 })}
    <div class="lf-form-actions">
      <button class="lf-btn lf-btn--primary" type="submit">${campaign ? "Save campaign" : "Create campaign"}</button>
      <button class="lf-btn lf-btn--ghost" type="button" data-close-modal>Cancel</button>
    </div>
  </form>`;
}

function bindCampaignForm(overlay, close, ctx, campaign, icps, onDone) {
  overlay.querySelectorAll("[data-close-modal]").forEach((button) => button.addEventListener("click", close));
  const form = overlay.querySelector("#campaign-form");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = new FormData(form);
    const providers = values.getAll("providers").map(String);
    const payload = {
      name: values.get("name"),
      icp_id: values.get("icp_id"),
      target_count: values.get("target_count"),
      status: values.get("status"),
      providers,
      config: { notes: values.get("notes") },
    };
    try {
      if (campaign) {
        await ctx.api(`/api/campaigns/${encodeURIComponent(campaign.id)}`, { method: "PUT", body: payload });
      } else {
        await ctx.api("/api/campaigns", { method: "POST", body: payload });
      }
      close();
      await onDone?.();
    } catch (error) {
      showFormError(form, error.message);
    }
  });
}

function campaignDetail(campaign, jobs) {
  const latest = jobs.find((job) => job.id === campaign.latest_job_id);
  return `<div class="lf-campaign-detail">
    <div class="lf-detail-grid lf-detail-grid--v2">
      <div>
        <div class="lf-kv"><span>Status</span><strong>${statusBadge(campaign.status)}</strong></div>
        <div class="lf-kv"><span>ICP</span><strong>${escapeText(campaign.icp_name || "No ICP")}</strong></div>
        <div class="lf-kv"><span>Target</span><strong>${formatNumber(campaign.target_count || 0)} businesses</strong></div>
        <div class="lf-kv"><span>Created</span><strong>${escapeText(formatDate(campaign.created_at))}</strong></div>
        <div class="lf-kv"><span>Accounts</span><strong>${formatNumber(campaign.account_count || 0)}</strong></div>
        <div class="lf-kv"><span>Awaiting review</span><strong>${formatNumber(campaign.review_count || 0)}</strong></div>
        <div class="lf-kv"><span>Providers</span><strong>${escapeText((campaign.providers || []).join(", ") || "workspace defaults")}</strong></div>
      </div>
      <div>
        <div class="lf-form-section-title">Latest research</div>
        ${latest ? `<div class="lf-inline-note">
          <strong>${escapeText(latest.name)}</strong>
          <p>${statusBadge(latest.status)} ${Math.round(Number(latest.progress || 0))}% · ${escapeText(latest.stage_label || "")}</p>
          <a class="lf-btn lf-btn--sm" href="/intelligence?job=${encodeURIComponent(latest.id)}">Open research details</a>
        </div>` : `<div class="lf-hint">No research job has been run for this campaign yet.</div>`}
        <div class="lf-actions lf-mt">
          <a class="lf-btn lf-btn--primary lf-btn--sm" href="/discover?campaign=${encodeURIComponent(campaign.id)}">Run discovery</a>
          <a class="lf-btn lf-btn--sm" href="/accounts?campaign_id=${encodeURIComponent(campaign.id)}">Accounts in campaign</a>
          <a class="lf-btn lf-btn--sm" href="/review?campaign_id=${encodeURIComponent(campaign.id)}">Review findings</a>
        </div>
      </div>
    </div>
    ${campaign.summary && Object.keys(campaign.summary).length ? `<div class="lf-research-meta">
      <span>${formatNumber(campaign.summary.found || 0)} found</span>
      <span>${formatNumber(campaign.summary.duplicates || 0)} duplicates</span>
      <span>${formatNumber(campaign.summary.awaiting_review || 0)} awaiting review</span>
      <span>Provider: ${escapeText(campaign.summary.provider || "—")}</span>
    </div>` : ""}
  </div>`;
}

export async function renderCampaigns(root, ctx) {
  const params = queryParams();
  root.innerHTML = loadingBlock("Loading campaigns", 3);
  let campaigns, icps, jobs;
  try {
    [campaigns, icps, jobs] = await Promise.all([
      ctx.api("/api/campaigns"),
      ctx.api("/api/icps"),
      ctx.api("/api/research/jobs").catch(() => ({ jobs: [] })),
    ]);
  } catch (error) {
    root.innerHTML = errorBlock("Campaigns could not load", error.message);
    root.querySelector("[data-retry]")?.addEventListener("click", () => renderCampaigns(root, ctx), { once: true });
    return;
  }
  const list = campaigns.campaigns || [];
  const profiles = icps.icps || [];
  const active = list.filter((campaign) => ["running", "paused"].includes(campaign.status)).length;
  root.innerHTML = `
    ${pageHead({
      eyebrow: "Acquisition",
      title: "Campaigns",
      subtitle: "Every campaign belongs to one workspace and one ICP. Discovery results flow into review before they enter the accounts database.",
      actions: `<a class="lf-btn lf-btn--ghost lf-btn--sm" href="/discover">Discover Businesses</a>
        <button type="button" class="lf-btn lf-btn--primary lf-btn--sm" id="new-campaign">${icon("plus", 14)} New Campaign</button>`,
      crumbs: [{ label: "Workspace", href: "/workspaces" }, { label: ctx.workspace?.name || "Workspace" }, { label: "Campaigns" }],
    })}
    ${workspaceLine(ctx)}
    <div class="lf-mini-stats">
      <div><strong>${formatNumber(list.length)}</strong><span>Total campaigns</span></div>
      <div><strong>${formatNumber(active)}</strong><span>Active</span></div>
      <div><strong>${formatNumber(list.reduce((sum, item) => sum + Number(item.account_count || 0), 0))}</strong><span>Accounts attached</span></div>
      <div><strong>${formatNumber(list.reduce((sum, item) => sum + Number(item.review_count || 0), 0))}</strong><span>Awaiting review</span></div>
    </div>
    <div class="lf-table-card">
      ${list.length ? `<div class="lf-table-scroll"><table class="lf-data-table">
        <thead><tr><th>Campaign</th><th>Status</th><th>Target</th><th>Outcome</th><th>Updated</th><th></th></tr></thead>
        <tbody>${list.map(campaignRow).join("")}</tbody>
      </table></div>` : emptyState({
        title: "No campaigns yet",
        body: "Create a campaign or start directly from Discover Businesses. The campaign remains associated with this workspace and its ICP.",
        action: `<a class="lf-btn lf-btn--primary" href="/discover">Discover Businesses</a><button type="button" class="lf-btn" id="empty-new-campaign">Create a campaign</button>`,
        iconName: "send",
      })}
    </div>`;

  const openCreate = () => {
    const modal = openModal({
      title: "New campaign",
      body: campaignForm(null, profiles),
      onMount(overlay, close) {
        bindCampaignForm(overlay, close, ctx, null, profiles, async () => {
          clearCampaignQuery();
          await renderCampaigns(root, ctx);
          await ctx.refreshShell();
        });
      },
    });
    return modal;
  };
  root.querySelector("#new-campaign")?.addEventListener("click", openCreate);
  root.querySelector("#empty-new-campaign")?.addEventListener("click", openCreate);
  if (params.get("new") === "1") openCreate();

  root.querySelectorAll("[data-edit-campaign]").forEach((button) => {
    button.addEventListener("click", () => {
      const campaign = list.find((item) => item.id === button.dataset.editCampaign);
      if (!campaign) return;
      openModal({
        title: `Edit ${campaign.name}`,
        body: campaignForm(campaign, profiles),
        onMount(overlay, close) {
          bindCampaignForm(overlay, close, ctx, campaign, profiles, async () => {
            clearCampaignQuery();
            await renderCampaigns(root, ctx);
            await ctx.refreshShell();
          });
        },
      });
    });
  });
  root.querySelectorAll("[data-delete-campaign]").forEach((button) => {
    button.addEventListener("click", async () => {
      const campaign = list.find((item) => item.id === button.dataset.deleteCampaign);
      if (!campaign) return;
      const confirmed = await showConfirm(
        `Delete “${campaign.name}”? Accounts remain, but the campaign relationship is removed.`,
        { title: "Delete campaign", okLabel: "Delete", kind: "danger" },
      );
      if (!confirmed) return;
      try {
        await ctx.api(`/api/campaigns/${encodeURIComponent(campaign.id)}`, { method: "DELETE" });
        await renderCampaigns(root, ctx);
        await ctx.refreshShell();
      } catch (error) {
        showAlert(error.message);
      }
    });
  });

  const campaignId = params.get("campaign");
  if (campaignId) {
    const campaign = list.find((item) => item.id === campaignId);
    if (campaign) {
      openModal({
        title: campaign.name,
        size: "lg",
        body: campaignDetail(campaign, jobs.jobs || []),
      });
    }
  }
}
