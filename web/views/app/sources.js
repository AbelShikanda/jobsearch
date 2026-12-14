/* Research sources and provider health. */
import { icon } from "../../lib/dom.js";
import { relativeTime, titleCase } from "../../lib/format.js";
import { showAlert } from "../../lib/alert.js";
import { badge, card, emptyState, errorBlock, loadingBlock, pageHead, workspaceLine } from "./shared.js";

const PROVIDERS = [
  ["openai", "OpenAI", "Structured business research and evidence-backed extraction.", "ai-config"],
  ["opencode", "OpenCode (pay-as-you-go)", "OpenAI-compatible inference at opencode.ai/inference/openai/v1.", "ai-config"],
  ["opencode_go", "OpenCode Go (subscription)", "OpenAI-compatible inference at opencode.ai/inference/go/openai/v1.", "ai-config"],
  ["serper", "Serper", "Public web search results and business websites.", "discovery"],
  ["brightdata", "Bright Data", "Local business map listings where configured.", "discovery"],
  ["google_places", "Google Places", "Places listings and local business details.", "discovery"],
  ["csv", "CSV / manual evidence", "Local records only. No network call and no key required.", "discovery"],
  ["hunter", "Hunter.io", "Optional contact discovery when enabled.", "discovery"],
];

function escapeText(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

export async function renderSources(root, ctx) {
  root.innerHTML = loadingBlock("Loading research sources", 2);
  let settings, status;
  try {
    [settings, status] = await Promise.all([
      ctx.api("/api/settings/global"),
      ctx.api("/api/intelligence/status"),
    ]);
  } catch (error) {
    root.innerHTML = errorBlock("Research sources could not load", error.message);
    root.querySelector("[data-retry]")?.addEventListener("click", () => renderSources(root, ctx), { once: true });
    return;
  }
  const providers = settings.providers || {};
  const enabledSources = new Set(settings.settings?.fallback_chain || []);
  const searchSources = new Set(["serper", "brightdata", "google_places", "csv"]);
  root.innerHTML = `
    ${pageHead({
      eyebrow: "Intelligence",
      title: "Research Sources",
      subtitle: "Inspect which permitted sources are configured, test their health, and review the evidence they have already returned.",
      actions: `<a class="lf-btn lf-btn--ghost lf-btn--sm" href="/settings?section=ai-config">AI Configuration</a>
        <a class="lf-btn lf-btn--ghost lf-btn--sm" href="/settings?section=discovery">Discovery Source Settings</a>`,
      crumbs: [{ label: "Workspace", href: "/workspaces" }, { label: ctx.workspace?.name || "Workspace" }, { label: "Research Sources" }],
    })}
    ${workspaceLine(ctx)}
    <div class="lf-inline-note"><strong>Configured vs. enabled.</strong> A source is <em>configured</em> when its API key is present. A search source is <em>enabled</em> when it is in the workspace fallback list used by campaigns with no explicit sources. Per-run selection is always available in <a href="/discover">Discover Businesses</a> and in each campaign.</div>
    <div class="lf-entity-grid">
      ${PROVIDERS.map(([key, label, description, section]) => {
        const provider = providers[key] || {};
        const isSearch = searchSources.has(key);
        const isAvailable = Boolean(provider.configured) || key === "csv";
        const inFallback = isSearch && enabledSources.has(key);
        const canToggle = isSearch && (isAvailable || inFallback);
        return `<article class="lf-entity-card">
          <div class="lf-entity-card-head"><div><div class="lf-entity-kicker">Research source</div><h3>${escapeText(label)}</h3></div>${isAvailable ? badge(key === "csv" ? "Built in" : "Configured", "success") : badge("Not configured", "warning")}</div>
          <p class="lf-entity-description">${escapeText(description)}</p>
          <div class="lf-entity-meta"><span>${key === "csv" ? "Built-in manual evidence source. No key or network call." : (provider.configured ? "Credentials detected in the local environment." : "Add a key in AI Configuration to enable this source.")}</span>${isSearch ? `<span>${inFallback ? (isAvailable ? "Included in the workspace fallback list." : "Listed in fallback, but unavailable until a key is added.") : "Not in the workspace fallback list."}</span>` : `<span>AI provider selection is controlled by AI Configuration.</span>`}</div>
          <div class="lf-entity-actions">
            ${key === "hunter" ? "" : `<button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-test-provider="${key}"${isAvailable ? "" : " disabled"}>Test connection</button>`}
            ${isSearch ? `<button type="button" class="lf-btn ${inFallback ? "lf-btn--ghost" : "lf-btn--primary"} lf-btn--sm" data-toggle-source="${key}" data-enabled="${inFallback ? "1" : "0"}"${canToggle ? "" : " disabled"}>${inFallback ? (isAvailable ? "Disable in fallback" : "Remove from fallback") : (isAvailable ? "Enable in fallback" : "Needs key")}</button>` : ""}
            <a class="lf-btn lf-btn--ghost lf-btn--sm" href="/settings?section=${section}">${isSearch ? (key === "csv" ? "Source settings" : "Add / remove key") : "Configure"}</a>
          </div>
          <div class="lf-provider-test" data-provider-result="${key}"></div>
        </article>`;
      }).join("")}
    </div>
    <div class="lf-overview-grid">
      ${card({
        title: `${icon("external", 16)} Recent research evidence`,
        description: "Observed URLs and the jobs that produced them.",
        body: (status.recent_sources || []).length ? `<div class="lf-source-list">${status.recent_sources.map((source) => `<a class="lf-source-item" href="${escapeText(source.url)}" target="_blank" rel="noreferrer"><strong>${escapeText(source.title || source.url)}</strong><span>${escapeText(source.source_type)} · ${escapeText(source.job_name || "")} · ${escapeText(relativeTime(source.observed_at))}</span></a>`).join("")}</div>` : emptyState({
          title: "No evidence has been collected yet",
          body: "Run a discovery campaign with a configured source. Every observed URL is retained as research evidence.",
          action: `<a class="lf-btn lf-btn--primary lf-btn--sm" href="/discover">Discover Businesses</a>`,
          iconName: "external",
        }),
        className: "lf-span-8",
      })}
      ${card({
        title: `${icon("shield", 16)} Source policy`,
        description: "Permitted and local-first.",
        body: `<ul class="lf-check-list">
          <li>Only public business websites, directories, search results, listings, job boards, announcements, and news are used.</li>
          <li>Credentials never leave the local server except to call the provider you configured.</li>
          <li>Research evidence is stored with the workspace and linked to the review item.</li>
          <li>Nothing is written to Accounts & Results until a reviewer accepts it.</li>
          <li>Provider failures are shown instead of being hidden behind invented results.</li>
        </ul>`,
        className: "lf-span-4",
      })}
    </div>`;

  root.querySelectorAll("[data-toggle-source]").forEach((button) => {
    button.addEventListener("click", async () => {
      const key = button.dataset.toggleSource;
      const enabled = button.dataset.enabled === "1";
      const chain = (settings.settings?.fallback_chain || []).slice();
      const next = enabled
        ? chain.filter((item) => item !== key)
        : [...chain.filter((item) => item !== key), key];
      button.disabled = true;
      try {
        await ctx.api("/api/settings/global", {
          method: "POST",
          body: { settings: { fallback_chain: next } },
        });
        await renderSources(root, ctx);
      } catch (error) {
        button.disabled = false;
        showAlert(error.message);
      }
    });
  });

  root.querySelectorAll("[data-test-provider]").forEach((button) => {
    button.addEventListener("click", async () => {
      const key = button.dataset.testProvider;
      const box = root.querySelector(`[data-provider-result="${key}"]`);
      button.disabled = true;
      box.innerHTML = `<span class="lf-hint">Testing ${escapeText(titleCase(key))}…</span>`;
      try {
        const result = await ctx.api("/api/settings/provider/test", { method: "POST", body: { provider: key }, timeout: 45000 });
        box.innerHTML = `<div class="lf-inline-note ${result.ok ? "" : "lf-inline-note--warning"}">${escapeText(result.message || (result.ok ? "Provider responded." : "Provider unavailable."))}${result.errors?.length ? `<br>${escapeText(result.errors[0]?.message || "")}` : ""}</div>`;
      } catch (error) {
        box.innerHTML = `<div class="lf-inline-note lf-inline-note--warning">${escapeText(error.message)}</div>`;
      } finally {
        button.disabled = false;
      }
    });
  });
}
