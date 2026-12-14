/* Reports & Analytics, including migrated legacy job-evidence reports. */
import { icon } from "../../lib/dom.js";
import { lineChart } from "../../lib/charts.js";
import { formatNumber } from "../../lib/format.js";
import {
  badge, card, downloadFile, emptyState, errorBlock, formatDate, loadingBlock,
  openModal, pageHead, queryParams, workspaceLine,
} from "./shared.js";
import { showAlert } from "../../lib/alert.js";

const RANGES = [
  ["7d", "Last 7 days"], ["30d", "Last 30 days"], ["90d", "Last 90 days"],
  ["12m", "Last 12 months"],
];

function escapeText(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

export async function renderReports(root, ctx) {
  const params = queryParams();
  const range = params.get("range") || "30d";
  root.innerHTML = loadingBlock("Loading reports", 3);
  let overview, reportsPayload, legacy;
  try {
    [overview, reportsPayload, legacy] = await Promise.all([
      ctx.api(`/api/overview?range=${encodeURIComponent(range)}`),
      ctx.api("/api/reports").catch(() => []),
      ctx.api("/api/stats").catch(() => null),
    ]);
  } catch (error) {
    root.innerHTML = errorBlock("Reports could not load", error.message);
    root.querySelector("[data-retry]")?.addEventListener("click", () => renderReports(root, ctx), { once: true });
    return;
  }
  const performance = overview.performance || {};
  const reports = Array.isArray(reportsPayload) ? reportsPayload : [];
  root.innerHTML = `
    ${pageHead({
      eyebrow: "Management",
      title: "Reports & Analytics",
      subtitle: "Workspace analytics plus the retained evidence and report archive from the legacy search pipeline.",
      actions: `<form class="lf-overview-filter" id="reports-range-form"><label class="lf-filter-inline"><span>Period</span><select class="lf-select lf-select--sm" name="range">${RANGES.map(([value, label]) => `<option value="${value}"${value === range ? " selected" : ""}>${label}</option>`).join("")}</select></label></form>
        <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" id="report-export">${icon("download", 14)} Export accounts CSV</button>
        <button type="button" class="lf-btn lf-btn--primary lf-btn--sm" id="print-report">Print / save PDF</button>`,
      crumbs: [{ label: "Workspace", href: "/workspaces" }, { label: ctx.workspace?.name || "Workspace" }, { label: "Reports & Analytics" }],
    })}
    ${workspaceLine(ctx)}
    <div class="lf-mini-stats">
      ${(overview.kpis || []).map((kpi) => `<div><strong>${formatNumber(kpi.value)}</strong><span>${escapeText(kpi.label)}</span></div>`).join("")}
    </div>
    <div class="lf-overview-grid">
      ${card({
        title: `${icon("up", 16)} Performance`,
        description: `${escapeText(overview.range?.label || range)} · ${escapeText(formatDate(overview.range?.start))} – ${escapeText(formatDate(overview.range?.end))}`,
        body: performance.labels?.length ? lineChart({
          labels: performance.labels,
          series: [
            { key: "discovered", label: "Discovered", color: "var(--secondary)", values: performance.discovered },
            { key: "qualified", label: "Qualified", color: "var(--accent)", values: performance.qualified },
            { key: "conversions", label: "Won", color: "var(--success)", values: performance.conversions },
          ],
          height: 280,
        }) : emptyState({ title: "No performance data in this period", body: "Choose another period or run discovery.", iconName: "up", compact: true }),
        className: "lf-span-8",
      })}
      ${card({
        title: `${icon("database", 16)} Pipeline snapshot`,
        description: "Accounts discovered in the selected period.",
        body: `<div class="lf-status-list">${(overview.pipeline || []).map((stage) => `<div class="lf-status-row"><span>${escapeText(stage.label)}</span><strong>${formatNumber(stage.count)}</strong></div>`).join("")}</div>`,
        className: "lf-span-4",
      })}
    </div>
    <div class="lf-overview-grid">
      ${card({
        title: `${icon("send", 16)} Campaign activity`,
        description: "Discovery and conversion volume for the period.",
        body: `<div class="lf-detail-grid lf-detail-grid--v2">
          <div><div class="lf-kv"><span>Businesses discovered</span><strong>${formatNumber(overview.kpis?.find((kpi) => kpi.key === "total_accounts")?.value || 0)}</strong></div>
          <div class="lf-kv"><span>Contacts found</span><strong>${formatNumber(overview.kpis?.find((kpi) => kpi.key === "contacts_found")?.value || 0)}</strong></div>
          <div class="lf-kv"><span>Meetings scheduled</span><strong>${formatNumber(overview.kpis?.find((kpi) => kpi.key === "meetings_scheduled")?.value || 0)}</strong></div></div>
          <div><div class="lf-kv"><span>Qualified leads</span><strong>${formatNumber(overview.kpis?.find((kpi) => kpi.key === "qualified_leads")?.value || 0)}</strong></div>
          <div class="lf-kv"><span>Emails sent</span><strong>${formatNumber(overview.kpis?.find((kpi) => kpi.key === "emails_sent")?.value || 0)}</strong></div>
          <div class="lf-kv"><span>Won businesses</span><strong>${formatNumber(overview.kpis?.find((kpi) => kpi.key === "won_businesses")?.value || 0)}</strong></div></div>
        </div>`,
        className: "lf-span-6",
      })}
      ${card({
        title: `${icon("spark", 16)} Legacy evidence retained`,
        description: "Job records remain linked as buying-intent evidence.",
        body: legacy ? `<div class="lf-status-list">
          <div class="lf-status-row"><span>Legacy job records</span><strong>${formatNumber(legacy.total || 0)}</strong></div>
          <div class="lf-status-row"><span>Organizations referenced</span><strong>${formatNumber(legacy.organizations || 0)}</strong></div>
          <div class="lf-status-row"><span>Average legacy score</span><strong>${formatNumber(legacy.avg_score || 0)}</strong></div>
          <div class="lf-status-row"><span>Sources</span><strong>${formatNumber((legacy.sources || []).length)}</strong></div>
        </div><div class="lf-inline-note">Job evidence is visible on each linked account. Rejected or stale legacy records were not deleted.</div>` : `<div class="lf-hint">Legacy statistics are unavailable in this database.</div>`,
        className: "lf-span-6",
      })}
    </div>
    <div class="lf-table-card">
      <div class="lf-card-head"><div><div class="lf-card-title">${icon("database", 16)} Legacy report archive</div><div class="lf-card-desc">Read-only text reports retained from the previous dashboard.</div></div></div>
      ${reports.length ? `<div class="lf-table-scroll"><table class="lf-data-table">
        <thead><tr><th>Report</th><th>Size</th><th>Modified</th><th></th></tr></thead>
        <tbody>${reports.map((report) => `<tr>
          <td><span class="lf-table-primary"><span>${escapeText(report.name)}</span><small>Retained report file</small></span></td>
          <td>${formatNumber(Math.round(Number(report.size || 0) / 1024))} KB</td>
          <td>${escapeText(report.modified || "")}</td>
          <td class="lf-table-actions"><button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-read-report="${escapeText(report.name)}">Read</button></td>
        </tr>`).join("")}</tbody>
      </table></div>` : emptyState({
        title: "No legacy reports retained",
        body: "Reports generated by the previous search pipeline will appear here if present. New LeadForge analytics are shown above.",
        iconName: "database",
      })}
    </div>`;

  root.querySelector('select[name="range"]')?.addEventListener("change", (event) => {
    ctx.navigate(`/reports?range=${encodeURIComponent(event.target.value)}`);
  });
  root.querySelector("#report-export")?.addEventListener("click", async () => {
    try {
      const payload = await ctx.api("/api/accounts/export?");
      downloadFile(payload.filename || "leadforge-accounts.csv", payload.csv);
    } catch (error) {
      showAlert(error.message);
    }
  });
  root.querySelector("#print-report")?.addEventListener("click", () => window.print());
  root.querySelectorAll("[data-read-report]").forEach((button) => {
    button.addEventListener("click", async () => {
      try {
        const payload = await ctx.api(`/api/report?name=${encodeURIComponent(button.dataset.readReport)}`);
        openModal({
          title: payload.name || "Legacy report",
          size: "lg",
          body: `<pre class="lf-report-text">${escapeText(payload.content || "")}</pre>`,
        });
      } catch (error) {
        showAlert(error.message);
      }
    });
  });
}
