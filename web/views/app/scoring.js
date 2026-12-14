/* Scoring & Insights: explainable fit, intent, and qualification. */
import { icon } from "../../lib/dom.js";
import { donutChart } from "../../lib/charts.js";
import { formatNumber, titleCase } from "../../lib/format.js";
import {
  badge, card, emptyState, errorBlock, formError, loadingBlock, pageHead,
  showFormError, textField, toneForScore, workspaceLine,
} from "./shared.js";
import { showAlert, showConfirm } from "../../lib/alert.js";

function escapeText(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

export async function renderScoring(root, ctx) {
  root.innerHTML = loadingBlock("Loading scoring insights", 2);
  let overview, top, needs, settingsPayload;
  try {
    [overview, top, needs, settingsPayload] = await Promise.all([
      ctx.api("/api/overview?range=12m"),
      ctx.api("/api/accounts?limit=10&sort=lead_desc"),
      ctx.api("/api/accounts?classification=needs_enrichment&limit=8"),
      ctx.api("/api/settings/global"),
    ]);
  } catch (error) {
    root.innerHTML = errorBlock("Scoring insights could not load", error.message);
    root.querySelector("[data-retry]")?.addEventListener("click", () => renderScoring(root, ctx), { once: true });
    return;
  }
  const settings = settingsPayload.settings || {};
  const distribution = overview.lead_score_distribution || [];
  const colors = { excellent: "var(--success)", strong: "var(--accent)", moderate: "var(--warning)", low: "var(--danger)" };
  const segments = distribution.map((item) => ({ key: item.key, label: item.label, value: item.count, percent: item.percent, color: colors[item.key] }));
  const topAccounts = top.accounts || [];
  const needsAccounts = needs.accounts || [];
  root.innerHTML = `
    ${pageHead({
      eyebrow: "Intelligence",
      title: "Scoring & Insights",
      subtitle: "Every score is deterministic and explainable. Fit, intent, and qualification come from stored account data, ICP rules, signals, and workspace settings — never from a black box.",
      actions: `<a class="lf-btn lf-btn--ghost lf-btn--sm" href="/settings?section=ai-config">Scoring Settings</a>
        <button type="button" class="lf-btn lf-btn--primary lf-btn--sm" id="rescore-all">${icon("refresh", 14)} Rescore all accounts</button>`,
      crumbs: [{ label: "Workspace", href: "/workspaces" }, { label: ctx.workspace?.name || "Workspace" }, { label: "Scoring & Insights" }],
    })}
    ${workspaceLine(ctx)}
    <div class="lf-mini-stats">
      <div><strong>${formatNumber(settings.qualification_threshold || 45)}</strong><span>Qualify threshold</span></div>
      <div><strong>${formatNumber(Math.round(Number(settings.fit_weight || 0.6) * 100))}%</strong><span>Fit weight</span></div>
      <div><strong>${formatNumber(Math.round(Number(settings.intent_weight || 0.4) * 100))}%</strong><span>Intent weight</span></div>
      <div><strong>${formatNumber(settings.signal_freshness_days || 90)}d</strong><span>Signal freshness</span></div>
    </div>
    <div class="lf-overview-grid">
      ${card({
        title: `${icon("target", 16)} Lead score distribution`,
        description: "All accounts discovered in the last 12 months.",
        body: segments.some((segment) => segment.value) ? donutChart(segments, { centerLabel: "scored accounts" }) : emptyState({ title: "No scored accounts yet", body: "Rescore accounts after discovery to populate this distribution.", iconName: "target", compact: true }),
        className: "lf-span-4",
      })}
      ${card({
        title: `${icon("up", 16)} Top opportunities`,
        description: "Highest deterministic lead scores in this workspace.",
        actions: `<a class="lf-btn lf-btn--ghost lf-btn--sm" href="/accounts?sort=lead_desc">View all</a>`,
        body: topAccounts.length ? `<div class="lf-detail-list">${topAccounts.map((account) => `<a class="lf-detail-row" href="/accounts/${encodeURIComponent(account.id)}"><div class="lf-detail-row-main"><div class="lf-detail-row-title">${escapeText(account.name)} <span class="lf-score-pill lf-score-pill--${toneForScore(account.lead_score)}">${formatNumber(account.lead_score)}</span></div><div class="lf-detail-row-meta"><span>${escapeText(account.category || "Uncategorised")}</span><span>Fit ${formatNumber(account.fit_score)}</span><span>Intent ${formatNumber(account.intent_score)}</span></div></div></a>`).join("")}</div>` : emptyState({ title: "No accounts yet", body: "Discover or import businesses, then score them.", iconName: "database", compact: true }),
        className: "lf-span-8",
      })}
      ${card({
        title: `${icon("spark", 16)} Needs enrichment`,
        description: "Accounts with no contacts or no score evidence.",
        actions: `<a class="lf-btn lf-btn--ghost lf-btn--sm" href="/accounts?classification=needs_enrichment">Open filtered list</a>`,
        body: needsAccounts.length ? `<div class="lf-detail-list">${needsAccounts.map((account) => `<a class="lf-detail-row" href="/accounts/${encodeURIComponent(account.id)}"><div class="lf-detail-row-main"><div class="lf-detail-row-title">${escapeText(account.name)}</div><div class="lf-detail-row-meta"><span>${formatNumber(account.contact_count || 0)} contacts</span><span>Score ${formatNumber(account.lead_score)}</span></div></div></a>`).join("")}</div>` : `<div class="lf-hint">Every account has contact or score evidence.</div>`,
        className: "lf-span-6",
      })}
      ${card({
        title: `${icon("info", 16)} How scoring works`,
        description: "Transparent inputs only.",
        body: `<ol class="lf-number-list">
          <li><strong>Fit</strong> — ICP category and location matches, website presence, description completeness, discovery confidence, capability match evidence.</li>
          <li><strong>Intent</strong> — documented signals by type, confidence and freshness, plus linked job evidence.</li>
          <li><strong>Lead score</strong> — fit × ${formatNumber(Math.round(Number(settings.fit_weight || 0.6) * 100))}% + intent × ${formatNumber(Math.round(Number(settings.intent_weight || 0.4) * 100))}%.</li>
          <li><strong>Qualification</strong> — lead score at or above ${formatNumber(settings.qualification_threshold || 45)}, unless disqualified by an ICP rule.</li>
        </ol>
        <div class="lf-signal-weights">${["hiring", "expansion", "technology", "news"].map((key) => `<span>${titleCase(key)} signal <strong>${formatNumber(settings[`signal_weight_${key}`] || 0)}</strong></span>`).join("")}</div>`,
        className: "lf-span-6",
      })}
      ${card({
        title: `${icon("settings", 16)} Scoring configuration`,
        description: "Fit and intent weights must add up to 1.0.",
        body: `<form class="lf-form" id="scoring-settings-form">${formError()}
          <div class="lf-row">
            ${textField({ name: "qualification_threshold", label: "Qualification threshold", type: "number", value: settings.qualification_threshold ?? 45, min: 0, max: 100 })}
            ${textField({ name: "signal_freshness_days", label: "Signal freshness (days)", type: "number", value: settings.signal_freshness_days || 90, min: 1, max: 3650 })}
          </div>
          <div class="lf-row">
            ${textField({ name: "fit_weight", label: "Fit weight", type: "number", value: settings.fit_weight ?? 0.6, min: 0, max: 1, step: 0.05 })}
            ${textField({ name: "intent_weight", label: "Intent weight", type: "number", value: settings.intent_weight ?? 0.4, min: 0, max: 1, step: 0.05 })}
          </div>
          <div class="lf-row">
            ${textField({ name: "signal_weight_hiring", label: "Hiring signal weight", type: "number", value: settings.signal_weight_hiring ?? 30, min: 0, max: 100 })}
            ${textField({ name: "signal_weight_expansion", label: "Expansion signal weight", type: "number", value: settings.signal_weight_expansion ?? 20, min: 0, max: 100 })}
          </div>
          <div class="lf-row">
            ${textField({ name: "signal_weight_technology", label: "Technology signal weight", type: "number", value: settings.signal_weight_technology ?? 25, min: 0, max: 100 })}
            ${textField({ name: "signal_weight_news", label: "News signal weight", type: "number", value: settings.signal_weight_news ?? 15, min: 0, max: 100 })}
          </div>
          <div class="lf-form-actions"><button class="lf-btn lf-btn--primary lf-btn--sm" type="submit">Save scoring configuration</button></div>
        </form>`,
        className: "lf-span-12",
      })}
    </div>`;

  const scoringForm = root.querySelector("#scoring-settings-form");
  scoringForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = new FormData(scoringForm);
    const numeric = {};
    for (const [key, value] of values.entries()) numeric[key] = Number(value);
    try {
      await ctx.api("/api/settings/global", { method: "POST", body: { settings: numeric } });
      await ctx.refreshShell();
      await renderScoring(root, ctx);
    } catch (error) {
      showFormError(scoringForm, error.message);
    }
  });

  root.querySelector("#rescore-all")?.addEventListener("click", async (event) => {
    const confirmed = await showConfirm(
      "Rescore every account in this workspace? Stage changes only happen for discovered/qualified accounts.",
      { title: "Rescore all accounts", okLabel: "Rescore all" },
    );
    if (!confirmed) return;
    const button = event.currentTarget;
    button.disabled = true;
    button.textContent = "Rescoring…";
    try {
      const result = await ctx.api("/api/accounts/score", { method: "POST", body: {}, timeout: 120000 });
      showAlert(`${result.scored} account(s) scored; ${result.qualified} at or above the qualification threshold.`);
      await renderScoring(root, ctx);
    } catch (error) {
      showAlert(error.message);
      button.disabled = false;
      button.textContent = "Rescore all accounts";
    }
  });
}
