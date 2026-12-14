/* AI Intelligence operational dashboard (separate from AI Configuration). */
import { icon } from "../../lib/dom.js";
import { formatNumber, relativeTime, titleCase } from "../../lib/format.js";
import {
  badge, card, emptyState, errorBlock, loadingBlock, openModal, pageHead,
  queryParams, statusBadge, workspaceLine,
} from "./shared.js";
import { showAlert } from "../../lib/alert.js";

function escapeText(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function jobRow(job) {
  return `<tr>
    <td><span class="lf-table-primary"><span>${escapeText(job.name)}</span><small>${escapeText(job.campaign_name || "No campaign")}</small></span></td>
    <td>${statusBadge(job.status)}</td>
    <td><div class="lf-progress-mini"><span style="width:${Math.max(2, Number(job.progress || 0))}%"></span></div><small>${Math.round(Number(job.progress || 0))}% · ${escapeText(job.stage_label || titleCase(job.stage))}</small></td>
    <td><span class="lf-table-cell-main">${formatNumber(job.total_found || 0)} found</span><small>${formatNumber(job.created_count || 0)} review · ${formatNumber(job.duplicate_count || 0)} duplicates</small></td>
    <td><span class="lf-table-cell-main">${escapeText(job.provider || "—")}</span><small>${escapeText(relativeTime(job.completed_at || job.created_at))}</small></td>
    <td class="lf-table-actions">
      <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-job-detail="${escapeText(job.id)}">Details</button>
      ${job.status === "running" || job.status === "queued" ? `<button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-job-control="pause" data-job-id="${escapeText(job.id)}">Pause</button>` : ""}
      ${job.status === "paused" ? `<button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-job-control="resume" data-job-id="${escapeText(job.id)}">Resume</button>` : ""}
      ${!['completed', 'failed', 'cancelled'].includes(job.status) ? `<button type="button" class="lf-btn lf-btn--ghost lf-btn--sm lf-text-danger" data-job-control="cancel" data-job-id="${escapeText(job.id)}">Cancel</button>` : ""}
      ${job.campaign_id ? `<a class="lf-btn lf-btn--ghost lf-btn--sm" href="/review?job=${encodeURIComponent(job.id)}">Review</a>` : ""}
    </td>
  </tr>`;
}

function providerList(providers) {
  return Object.entries(providers || {}).map(([key, provider]) => `
    <div class="lf-status-row">
      <span>${escapeText(provider.label || titleCase(key))}</span>
      ${provider.configured ? badge("Configured", "success") : badge("Not configured", "warning")}
    </div>`).join("");
}

async function showJobDetail(ctx, jobId) {
  let payload;
  try {
    payload = await ctx.api(`/api/research/jobs/${encodeURIComponent(jobId)}`);
  } catch (error) {
    showAlert(error.message);
    return;
  }
  const job = payload.job;
  openModal({
    title: job.name,
    size: "lg",
    body: `<div class="lf-detail-grid lf-detail-grid--v2">
      <div>
        <div class="lf-kv"><span>Status</span><strong>${statusBadge(job.status)}</strong></div>
        <div class="lf-kv"><span>Progress</span><strong>${Math.round(Number(job.progress || 0))}% · ${escapeText(job.stage_label || "")}</strong></div>
        <div class="lf-kv"><span>Provider</span><strong>${escapeText(job.provider || "—")}</strong></div>
        <div class="lf-kv"><span>Campaign</span><strong>${escapeText(job.campaign_name || "—")}</strong></div>
        <div class="lf-kv"><span>Query</span><strong>${escapeText(job.query || "—")}</strong></div>
        <div class="lf-kv"><span>Found</span><strong>${formatNumber(job.total_found || 0)}</strong></div>
        <div class="lf-kv"><span>Awaiting review</span><strong>${formatNumber(job.created_count || 0)}</strong></div>
        <div class="lf-kv"><span>Duplicates</span><strong>${formatNumber(job.duplicate_count || 0)}</strong></div>
        ${job.error ? `<div class="lf-inline-note lf-inline-note--warning">${escapeText(job.error)}</div>` : ""}
      </div>
      <div>
        <div class="lf-form-section-title">Research sources (${formatNumber(payload.sources?.length || 0)})</div>
        <div class="lf-source-list">${(payload.sources || []).length ? payload.sources.slice(0, 30).map((source) => `<a class="lf-source-item" href="${escapeText(source.url)}" target="_blank" rel="noreferrer"><strong>${escapeText(source.title || source.url)}</strong><span>${escapeText(source.source_type)} · ${escapeText(relativeTime(source.observed_at))}</span></a>`).join("") : `<div class="lf-hint">No source rows were recorded.</div>`}</div>
      </div>
    </div>
    <div class="lf-form-section-title">Review queue (${formatNumber(payload.reviews?.length || 0)})</div>
    <div class="lf-source-list">${(payload.reviews || []).length ? payload.reviews.slice(0, 30).map((review) => `<div class="lf-source-item"><strong>${escapeText(review.candidate_data?.name || "Finding")}</strong><span>${statusBadge(review.status)} score ${formatNumber(review.lead_score)} · confidence ${formatNumber(Math.round(Number(review.confidence || 0) * 100))}%</span></div>`).join("") : `<div class="lf-hint">No review rows were created.</div>`}</div>`,
  });
}

export async function renderIntelligence(root, ctx) {
  const params = queryParams();
  root.innerHTML = loadingBlock("Loading intelligence status", 3);
  let status, jobsPayload;
  try {
    [status, jobsPayload] = await Promise.all([
      ctx.api("/api/intelligence/status"),
      ctx.api("/api/research/jobs"),
    ]);
  } catch (error) {
    root.innerHTML = errorBlock("AI Intelligence could not load", error.message);
    root.querySelector("[data-retry]")?.addEventListener("click", () => renderIntelligence(root, ctx), { once: true });
    return;
  }
  const jobs = jobsPayload.jobs || [];
  const counts = status.job_counts || {};
  root.innerHTML = `
    ${pageHead({
      eyebrow: "Intelligence",
      title: "AI Intelligence",
      subtitle: "The operational intelligence engine: research jobs, extraction, knowledge matching, scoring, review, and promotion. Provider API keys live in AI Configuration, not here.",
      actions: `<a class="lf-btn lf-btn--ghost lf-btn--sm" href="/settings?section=ai-config">AI Configuration</a>
        <a class="lf-btn lf-btn--primary lf-btn--sm" href="/discover">New Research</a>`,
      crumbs: [{ label: "Workspace", href: "/workspaces" }, { label: ctx.workspace?.name || "Workspace" }, { label: "AI Intelligence" }],
    })}
    ${workspaceLine(ctx)}
    <div class="lf-mini-stats">
      <div><strong>${formatNumber(status.active_jobs || 0)}</strong><span>Active jobs</span></div>
      <div><strong>${formatNumber(counts.completed || 0)}</strong><span>Completed research</span></div>
      <div><strong>${formatNumber(status.pending_review || 0)}</strong><span>Awaiting review</span></div>
      <div><strong>${formatNumber(status.failed_jobs || 0)}</strong><span>Failed operations</span></div>
    </div>
    <div class="lf-overview-grid">
      ${card({
        title: `${icon("spark", 16)} Provider status`,
        description: "AI Configuration supplies these credentials to research.",
        body: `<div class="lf-status-list">${providerList(status.providers)}</div>
          <div class="lf-inline-note">Configured providers: ${escapeText((status.configured_providers || []).join(", ") || "none")}.
          <a href="/settings?section=ai-config">Open AI Configuration</a></div>`,
        className: "lf-span-4",
      })}
      ${card({
        title: `${icon("database", 16)} Provider usage`,
        description: "Research jobs by the provider that returned candidates.",
        body: (status.provider_usage || []).length ? `<div class="lf-status-list">${status.provider_usage.map((item) => `<div class="lf-status-row"><span>${escapeText(titleCase(item.provider))}</span><strong>${formatNumber(item.jobs)} job(s)</strong></div>`).join("")}</div>` : emptyState({ title: "No provider usage yet", body: "Run research to see which provider produced candidates.", iconName: "database", compact: true }),
        className: "lf-span-4",
      })}
      ${card({
        title: `${icon("check", 16)} Review pipeline`,
        description: "Validated findings before promotion.",
        body: `<div class="lf-status-list">
          ${Object.entries({ pending: "Pending", accepted: "Accepted", rejected: "Rejected", duplicate: "Duplicate", more_research: "More research" }).map(([key, label]) => `<div class="lf-status-row"><span>${label}</span><strong>${formatNumber(status.review_counts?.[key] || 0)}</strong></div>`).join("")}
        </div>
        <div class="lf-actions lf-mt"><a class="lf-btn lf-btn--sm" href="/review">Open Review & Processing</a><a class="lf-btn lf-btn--ghost lf-btn--sm" href="/sources">Research Sources</a></div>`,
        className: "lf-span-4",
      })}
    </div>
    <div class="lf-table-card">
      <div class="lf-card-head"><div><div class="lf-card-title">${icon("send", 16)} Research jobs</div><div class="lf-card-desc">Background work, progress, failures, and the path to review.</div></div></div>
      ${jobs.length ? `<div class="lf-table-scroll"><table class="lf-data-table">
        <thead><tr><th>Job</th><th>Status</th><th>Progress</th><th>Findings</th><th>Provider / started</th><th></th></tr></thead>
        <tbody>${jobs.map(jobRow).join("")}</tbody>
      </table></div>` : emptyState({
        title: "No research jobs yet",
        body: "Start a discovery campaign to see research progress, extracted evidence, and review items here.",
        action: `<a class="lf-btn lf-btn--primary" href="/discover">Discover Businesses</a>`,
        iconName: "spark",
      })}
    </div>
    <div class="lf-overview-grid">
      ${card({
        title: `${icon("external", 16)} Recent findings`,
        description: "Evidence URLs observed by completed research.",
        body: (status.recent_sources || []).length ? `<div class="lf-source-list">${status.recent_sources.map((source) => `<a class="lf-source-item" href="${escapeText(source.url)}" target="_blank" rel="noreferrer"><strong>${escapeText(source.title || source.url)}</strong><span>${escapeText(source.job_name || "")} · ${escapeText(relativeTime(source.observed_at))}</span></a>`).join("")}</div>` : emptyState({ title: "No findings yet", body: "Research sources will be listed here with timestamps.", iconName: "external", compact: true }),
        className: "lf-span-6",
      })}
      ${card({
        title: `${icon("info", 16)} Processing logs`,
        description: "Failures and provider notes, honestly recorded.",
        body: jobs.some((job) => job.error) ? `<div class="lf-log-list">${jobs.filter((job) => job.error).slice(0, 12).map((job) => `<div class="lf-log-row"><strong>${escapeText(job.name)}</strong><span>${statusBadge(job.status)} ${escapeText(job.error)}</span><em>${escapeText(relativeTime(job.updated_at))}</em></div>`).join("")}</div>` : `<div class="lf-hint">No provider errors or failed jobs recorded in this workspace.</div>`,
        className: "lf-span-6",
      })}
    </div>`;

  root.querySelectorAll("[data-job-detail]").forEach((button) => {
    button.addEventListener("click", () => showJobDetail(ctx, button.dataset.jobDetail));
  });
  root.querySelectorAll("[data-job-control]").forEach((button) => {
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        await ctx.api(`/api/research/jobs/${encodeURIComponent(button.dataset.jobId)}/${button.dataset.jobControl}`, { method: "POST", body: {} });
        await renderIntelligence(root, ctx);
      } catch (error) {
        showAlert(error.message);
        button.disabled = false;
      }
    });
  });
  if (params.get("job")) showJobDetail(ctx, params.get("job"));
}
