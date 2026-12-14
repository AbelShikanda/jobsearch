/* Overview analytics home page. */
import { icon } from "../../lib/dom.js";
import { lineChart, sparkline, donutChart } from "../../lib/charts.js";
import { formatNumber, relativeTime, titleCase } from "../../lib/format.js";
import {
  badge, card, emptyState, errorBlock, formatDate, loadingBlock, pageHead,
  queryParams, statusBadge, toneForScore, truncate, workspaceLine,
} from "./shared.js";

const RANGE_OPTIONS = [
  ["7d", "Last 7 days"], ["30d", "Last 30 days"], ["90d", "Last 90 days"],
  ["12m", "Last 12 months"], ["custom", "Custom range"],
];

const ACTIVITY_META = {
  discovery: ["search", "New account discovered"],
  account_updated: ["edit", "Account information updated"],
  contact_added: ["target", "Contact added"],
  signal_added: ["spark", "Signal detected"],
  campaign_completed: ["check", "Campaign completed"],
  stage_change: ["up", "Sales stage changed"],
  pitch_draft: ["send", "Pitch generated"],
  note: ["edit", "Note added"],
  follow_up: ["target", "Follow-up scheduled"],
  qualification_change: ["check", "Qualification updated"],
  research_promoted: ["check", "Research finding promoted"],
  email_sent: ["send", "Email marked as sent"],
  outreach_sent: ["send", "Outreach recorded"],
};

function kpiChange(change) {
  if (change == null) {
    return `<span class="lf-kpi-change is-neutral">No prior-period data</span>`;
  }
  if (change > 0) return `<span class="lf-kpi-change is-up">${icon("up", 11)} ${formatNumber(change, { maximumFractionDigits: 1 })}% vs previous period</span>`;
  if (change < 0) return `<span class="lf-kpi-change is-down">${icon("down", 11)} ${formatNumber(Math.abs(change), { maximumFractionDigits: 1 })}% vs previous period</span>`;
  return `<span class="lf-kpi-change is-neutral">No change vs previous period</span>`;
}

function kpiCard(item) {
  const tone = toneForScore(item.key === "total_accounts" ? 65 : 72);
  return `<article class="lf-kpi-card" title="${ctxEscape(item.tooltip)}">
    <div class="lf-kpi-top">
      <span class="lf-kpi-icon lf-kpi-icon--${tone}">${icon(item.icon || "spark", 17)}</span>
      <span class="lf-kpi-label">${ctxEscape(item.label)}${icon("info", 12)}</span>
    </div>
    <div class="lf-kpi-value">${formatNumber(item.value)}</div>
    ${kpiChange(item.change)}
    <div class="lf-kpi-spark">${sparkline(item.sparkline, { width: 170, height: 38, tone })}</div>
  </article>`;
}

function ctxEscape(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/"/g, "&quot;")
    .replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function dateFilter(data, params) {
  const selected = data?.range?.id || params.get("range") || "30d";
  return `<form class="lf-overview-filter" id="overview-range-form">
    <label class="lf-filter-inline">
      <span>Period</span>
      <select class="lf-select lf-select--sm" name="range">
        ${RANGE_OPTIONS.map(([value, label]) => `<option value="${value}"${selected === value ? " selected" : ""}>${label}</option>`).join("")}
      </select>
    </label>
    <label class="lf-filter-inline lf-custom-date">
      <span>From</span>
      <input class="lf-input lf-input--sm" type="date" name="start" value="${ctxEscape(params.get("start") || "")}">
    </label>
    <label class="lf-filter-inline lf-custom-date">
      <span>To</span>
      <input class="lf-input lf-input--sm" type="date" name="end" value="${ctxEscape(params.get("end") || "")}">
    </label>
    <button type="submit" class="lf-btn lf-btn--sm">${icon("refresh", 13)} Apply</button>
    <span class="lf-filter-period">${ctxEscape(data?.range?.label || "")} · ${ctxEscape(formatDate(data?.range?.start))} – ${ctxEscape(formatDate(data?.range?.end))}</span>
  </form>`;
}

function performanceCard(data) {
  const performance = data.performance || {};
  if (!performance.labels?.length) {
    return card({
      title: `${icon("up", 16)} Performance Overview`,
      description: "Businesses discovered, qualified leads, and conversions.",
      body: emptyState({
        title: "No performance data in this period",
        body: "Discovery and pipeline events will appear here as soon as they are recorded.",
        iconName: "up",
        compact: true,
      }),
    });
  }
  return card({
    title: `${icon("up", 16)} Performance Overview`,
    description: "Businesses discovered, qualified leads, and conversions over the selected period.",
    actions: `<div class="lf-chart-legend-inline">
      <span><i style="background:var(--secondary)"></i>Discovered</span>
      <span><i style="background:var(--accent)"></i>Qualified</span>
      <span><i style="background:var(--success)"></i>Conversions</span>
    </div>`,
    body: lineChart({
      labels: performance.labels,
      series: [
        { key: "discovered", label: "Discovered", color: "var(--secondary)", values: performance.discovered },
        { key: "qualified", label: "Qualified", color: "var(--accent)", values: performance.qualified },
        { key: "conversions", label: "Conversions", color: "var(--success)", values: performance.conversions },
      ],
      height: 300,
    }),
    className: "lf-span-8",
  });
}

function distributionCard(data) {
  const counts = data.lead_score_distribution || [];
  const total = counts.reduce((sum, item) => sum + Number(item.count || 0), 0);
  const colors = {
    excellent: "var(--success)", strong: "var(--accent)",
    moderate: "var(--warning)", low: "var(--danger)",
  };
  const segments = counts.map((item) => ({
    key: item.key, label: item.label, value: item.count,
    percent: item.percent, color: colors[item.key] || "var(--muted)",
  }));
  return card({
    title: `${icon("target", 16)} Lead Score Distribution`,
    description: "Click a band to open the matching accounts.",
    body: total ? `<div data-score-donut>${donutChart(segments, { centerLabel: "scored leads" })}</div>` : emptyState({
      title: "No scores in this period",
      body: "Run scoring on discovered accounts to populate this distribution.",
      action: '<a class="lf-btn lf-btn--sm" href="/scoring">Open Scoring & Insights</a>',
      iconName: "target",
      compact: true,
    }),
    className: "lf-span-4",
  });
}

function categoriesCard(data) {
  const items = data.top_categories || [];
  return card({
    title: `${icon("box", 16)} Top Business Categories`,
    description: "Industries discovered in the selected period.",
    body: items.length ? `<div class="lf-category-list">
      ${items.map((item) => `<button type="button" class="lf-category-row" data-category="${ctxEscape(item.category)}">
        <span class="lf-category-name">${ctxEscape(item.category)}</span>
        <span class="lf-category-track"><span style="width:${Math.max(2, item.percent)}%"></span></span>
        <span class="lf-category-count">${formatNumber(item.count)} <em>${formatNumber(item.percent, { maximumFractionDigits: 1 })}%</em></span>
      </button>`).join("")}
    </div>` : emptyState({
      title: "No categories yet",
      body: "Discovered businesses are grouped by industry here.",
      iconName: "box", compact: true,
    }),
    className: "lf-span-4",
  });
}

function pipelineCard(data) {
  const stages = data.pipeline || [];
  const total = stages.reduce((sum, item) => sum + item.count, 0);
  const max = Math.max(1, ...stages.map((item) => item.count));
  return card({
    title: `${icon("send", 16)} Sales Pipeline Overview`,
    description: "Accounts discovered in the period, by current stage.",
    body: total ? `<div class="lf-pipeline-list">
      ${stages.map((item) => `<button type="button" class="lf-pipeline-row" data-stage="${ctxEscape(item.stage)}">
        <span class="lf-pipeline-stage">${ctxEscape(item.label)}</span>
        <span class="lf-pipeline-track"><span style="width:${Math.max(2, Math.round((item.count / max) * 100))}%"></span></span>
        <strong>${formatNumber(item.count)}</strong>
      </button>`).join("")}
    </div>` : emptyState({
      title: "No pipeline activity yet",
      body: "Start a discovery campaign to build the pipeline.",
      action: '<a class="lf-btn lf-btn--primary lf-btn--sm" href="/discover">Discover Businesses</a>',
      iconName: "send", compact: true,
    }),
    className: "lf-span-4",
  });
}

function recentActivityCard(data) {
  const activities = data.recent_activity || [];
  return card({
    title: `${icon("spark", 16)} Recent Activity`,
    description: "Operational events across this workspace.",
    actions: `<a class="lf-btn lf-btn--ghost lf-btn--sm" href="/intelligence">Intelligence</a>`,
    body: activities.length ? `<div class="lf-activity-list">
      ${activities.map((activity) => {
        const [iconName, fallback] = ACTIVITY_META[activity.type] || ["spark", titleCase(activity.type || "event")];
        const to = activity.metadata?.to ? ` → ${titleCase(activity.metadata.to)}` : "";
        return `<a class="lf-activity-row" href="${activity.account_id ? `/accounts/${encodeURIComponent(activity.account_id)}` : "/intelligence"}">
          <span class="lf-activity-icon">${icon(iconName, 14)}</span>
          <span class="lf-activity-main">
            <strong>${ctxEscape(activity.subject || fallback)}${ctxEscape(to)}</strong>
            <span>${activity.account_name ? `${ctxEscape(activity.account_name)} · ` : ""}${ctxEscape(truncate(activity.body || fallback, 100))}</span>
          </span>
          <em>${ctxEscape(relativeTime(activity.created_at))}</em>
        </a>`;
      }).join("")}
    </div>` : emptyState({
      title: "No activity in this period",
      body: "Discovery, stage changes, notes, and pitches will appear here.",
      iconName: "spark", compact: true,
    }),
    className: "lf-span-7",
  });
}

function quickActionsCard(data) {
  return card({
    title: `${icon("plus", 16)} Quick Actions`,
    description: "The most common ways to keep momentum.",
    body: `<div class="lf-quick-actions">
      ${(data.quick_actions || []).map((action) => `<a class="lf-quick-action" href="${ctxEscape(action.href)}">
        <span class="lf-quick-action-icon">${icon(action.icon || "plus", 17)}</span>
        <span>${ctxEscape(action.label)}</span>
      </a>`).join("")}
    </div>`,
    className: "lf-span-5",
  });
}

function knowledgeCard(data) {
  const knowledge = data.knowledge || {};
  return card({
    title: `${icon("lock", 16)} Knowledge & Skills Summary`,
    description: "Workspace context available to the intelligence engine.",
    actions: `<a class="lf-btn lf-btn--ghost lf-btn--sm" href="/knowledge">Manage</a>`,
    body: `<div class="lf-summary-grid">
      <a href="/knowledge" class="lf-summary-tile"><strong>${formatNumber(knowledge.documents)}</strong><span>Documents</span></a>
      <a href="/skills" class="lf-summary-tile"><strong>${formatNumber(knowledge.skills)}</strong><span>Skills</span></a>
      <a href="/products" class="lf-summary-tile"><strong>${formatNumber(knowledge.products)}</strong><span>Products & services</span></a>
      <a href="/knowledge" class="lf-summary-tile"><strong>${formatNumber(knowledge.chunks)}</strong><span>Indexed excerpts</span></a>
    </div>
    ${knowledge.documents === 0 ? `<div class="lf-inline-note">Upload your CV, portfolio, or capability statement so LeadForge can explain why a business matches what you offer.</div>` : ""}`,
    className: "lf-span-6",
  });
}

function intelligenceCard(data) {
  const intelligence = data.intelligence || {};
  const last = intelligence.last_research;
  return card({
    title: `${icon("spark", 16)} Intelligence Status`,
    description: "Providers, research, and items waiting for attention.",
    actions: `<a class="lf-btn lf-btn--ghost lf-btn--sm" href="/intelligence">Open AI Intelligence</a>`,
    body: `<div class="lf-status-list">
      <div class="lf-status-row"><span>AI provider</span>${badge(titleCase(intelligence.ai_provider_status || "unknown"), intelligence.ai_provider_status === "configured" ? "success" : "warning")}</div>
      <div class="lf-status-row"><span>Discovery engine</span>${badge(titleCase(intelligence.discovery_engine_status || "unknown"), intelligence.discovery_engine_status === "ready" ? "success" : "warning")}</div>
      <div class="lf-status-row"><span>Last successful research</span><strong>${last ? ctxEscape(last.name || "Research job") + ` · ${ctxEscape(relativeTime(last.completed_at || last.created_at))}` : "No completed research yet"}</strong></div>
      <div class="lf-status-row"><span>Accounts awaiting processing</span><strong>${formatNumber(intelligence.accounts_awaiting_processing)}</strong></div>
      <div class="lf-status-row"><span>Items awaiting review</span><a href="/review">${formatNumber(intelligence.items_awaiting_review)}</a></div>
      <div class="lf-status-row"><span>Failed jobs</span><strong class="${intelligence.failed_jobs ? "lf-text-danger" : ""}">${formatNumber(intelligence.failed_jobs)}</strong></div>
    </div>
    ${intelligence.configured_providers?.length ? "" : `<div class="lf-inline-note lf-inline-note--warning">No provider keys are configured. Add them in <a href="/settings?section=ai-config">AI Configuration</a>.</div>`}`,
    className: "lf-span-6",
  });
}

export async function renderOverview(root, ctx) {
  const params = queryParams();
  const range = params.get("range") || "30d";
  const query = new URLSearchParams({ range });
  if (params.get("start")) query.set("start", params.get("start"));
  if (params.get("end")) query.set("end", params.get("end"));
  root.innerHTML = loadingBlock("Loading overview", 4);
  let data;
  try {
    data = await ctx.api(`/api/overview?${query.toString()}`);
  } catch (error) {
    root.innerHTML = errorBlock("Overview could not load", error.message);
    root.querySelector("[data-retry]")?.addEventListener("click", () => renderOverview(root, ctx), { once: true });
    return;
  }
  const isEmpty = data.empty;
  root.innerHTML = `
    ${pageHead({
      eyebrow: "Command center",
      title: "Overview",
      subtitle: "Your lead generation command center.",
      actions: `${badge(ctx.workspace?.name || "Workspace", "accent")}${dateFilter(data, params)}`,
      crumbs: [{ label: "Workspace", href: "/workspaces" }, { label: ctx.workspace?.name || "Default Workspace" }, { label: "Overview" }],
    })}
    ${workspaceLine(ctx)}
    ${isEmpty ? `<div class="lf-overview-empty-banner">
      <div><strong>No activity in this period yet.</strong><span>Start your first discovery campaign to find potential customers, or widen the date range to include older accounts. Every metric below comes from persisted workspace data.</span></div>
      <div class="lf-actions">
        <a class="lf-btn lf-btn--primary" href="/discover">Discover Businesses</a>
        <a class="lf-btn lf-btn--ghost" href="/overview?range=12m">View last 12 months</a>
      </div>
    </div>` : ""}
    <div class="lf-kpi-grid">${(data.kpis || []).map(kpiCard).join("")}</div>
    <div class="lf-overview-grid">
      ${performanceCard(data)}
      ${distributionCard(data)}
      ${categoriesCard(data)}
      ${pipelineCard(data)}
      ${recentActivityCard(data)}
      ${quickActionsCard(data)}
      ${knowledgeCard(data)}
      ${intelligenceCard(data)}
    </div>`;

  const form = root.querySelector("#overview-range-form");
  form?.addEventListener("submit", (event) => {
    event.preventDefault();
    const values = new FormData(form);
    const next = new URLSearchParams({ range: String(values.get("range") || "30d") });
    if (values.get("start")) next.set("start", String(values.get("start")));
    if (values.get("end")) next.set("end", String(values.get("end")));
    ctx.navigate(`/overview?${next.toString()}`);
  });
  form?.querySelector('select[name="range"]')?.addEventListener("change", () => {
    form.requestSubmit();
  });

  root.querySelector("[data-score-donut]")?.addEventListener("click", (event) => {
    const segment = event.target.closest("[data-segment]");
    if (!segment) return;
    const ranges = {
      excellent: [80, 100], strong: [60, 79], moderate: [40, 59], low: [0, 39],
    };
    const [min, max] = ranges[segment.dataset.segment] || [0, 100];
    ctx.navigate(`/accounts?min_lead_score=${min}&max_lead_score=${max}`);
  });
  root.querySelectorAll("[data-category]").forEach((button) => {
    button.addEventListener("click", () => {
      ctx.navigate(`/accounts?category=${encodeURIComponent(button.dataset.category)}`);
    });
  });
  root.querySelectorAll("[data-stage]").forEach((button) => {
    button.addEventListener("click", () => {
      ctx.navigate(`/accounts?stage=${encodeURIComponent(button.dataset.stage)}`);
    });
  });
}
