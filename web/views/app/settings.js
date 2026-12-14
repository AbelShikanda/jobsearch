/* Organised settings: general, appearance, AI, sources, email, data, system. */
import { icon, toast } from "../../lib/dom.js";
import { applyTheme, THEMES } from "../../lib/theme.js";
import { formatNumber, relativeTime, titleCase } from "../../lib/format.js";
import {
  applyUpdate as applyPwaUpdate, checkForUpdates as checkPwaUpdates,
  getPwaState, promptInstall as promptPwaInstall,
} from "../../lib/pwa.js";
import {
  badge, card, downloadFile, emptyState, errorBlock, formError, loadingBlock,
  pageHead, queryParams, showFormError, statusBadge, switchField, textField,
  textareaField, workspaceLine,
} from "./shared.js";
import { showAlert, showConfirm } from "../../lib/alert.js";

const SECTIONS = [
  ["general", "General", "settings"],
  ["appearance", "Appearance", "sun"],
  ["ai-config", "AI Configuration", "key"],
  ["discovery", "Discovery Sources", "external"],
  ["email", "Email & Sender Identity", "send"],
  ["data", "Data Management", "database"],
  ["suppression", "Suppression Management", "shield"],
  ["notifications", "Notifications", "info"],
  ["app", "App & Updates", "download"],
  ["system", "System", "alert"],
  ["server", "Server", "refresh"],
  ["legacy", "Legacy & Advanced", "refresh"],
];

const THEME_COPY = {
  midnight: "Dark, elegant, high-contrast. The default command-center theme.",
  ivory: "Warm paper tones with a serif display face for quieter work.",
  signal: "Pure black, sharp corners, and signal-green accents.",
};

function escapeText(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function settingsNav(section) {
  return `<nav class="lf-settings-nav" aria-label="Settings sections">
    ${SECTIONS.map(([id, label, iconName]) => `<a class="lf-settings-nav-item${section === id ? " is-active" : ""}" href="/settings?section=${id}">${icon(iconName, 15)}<span>${label}</span></a>`).join("")}
  </nav>`;
}

function secretField(settings, key, label, help = "") {
  const secret = settings.secrets?.[key] || {};
  return `<div class="lf-secret-field">
    ${secret.configured ? badge("Configured", "success") : badge("Not set", "warning")}
    ${secret.configured ? `<span class="lf-secret-preview">${escapeText(secret.preview || "••••")} · ${escapeText(secret.env || "")}</span>` : ""}
    <label class="lf-field"><span class="lf-label">${escapeText(label)}</span>
      <input class="lf-input" type="password" name="secret_${escapeText(key)}" value="" autocomplete="new-password" placeholder="${secret.configured ? "Leave blank to keep the saved key" : "Paste a new key"}">
      ${help ? `<span class="lf-hint">${escapeText(help)} Saved secrets are never returned by the API.</span>` : ""}
    </label>
    ${secret.configured ? `<label class="lf-check"><input type="checkbox" name="clear_${escapeText(key)}"><span>Clear this saved key</span></label>` : ""}
  </div>`;
}

function saveBar(label = "Save settings") {
  return `<div class="lf-form-actions"><button class="lf-btn lf-btn--primary" type="submit">${escapeText(label)}</button><span class="lf-hint">Changes apply to this local LeadForge instance.</span></div>`;
}

function generalSection(settings, ctx) {
  const value = settings.settings || {};
  return `<form class="lf-form lf-settings-form" id="settings-general">${formError()}
    <div class="lf-form-section">
      <div class="lf-form-section-title">Application preferences</div>
      <div class="lf-row">
        <label class="lf-field"><span class="lf-label">Default workspace</span>
          <select class="lf-select" name="default_workspace_id"><option value="">Use the workspace marked default</option>${ctx.workspaces.map((workspace) => `<option value="${escapeText(workspace.id)}"${value.default_workspace_id === workspace.id ? " selected" : ""}>${escapeText(workspace.name)}</option>`).join("")}</select>
        </label>
        <label class="lf-field"><span class="lf-label">Default date range</span>
          <select class="lf-select" name="date_range">${[["7d", "Last 7 days"], ["30d", "Last 30 days"], ["90d", "Last 90 days"], ["12m", "Last 12 months"]].map(([id, label]) => `<option value="${id}"${value.date_range === id ? " selected" : ""}>${label}</option>`).join("")}</select>
        </label>
      </div>
      <div class="lf-row">
        <label class="lf-field"><span class="lf-label">Date format</span>
          <select class="lf-select" name="date_format">${[["iso", "ISO (2026-12-13)"], ["locale_short", "Locale short"], ["locale_long", "Locale long"], ["relative", "Relative"]].map(([id, label]) => `<option value="${id}"${value.date_format === id ? " selected" : ""}>${label}</option>`).join("")}</select>
        </label>
        ${textField({ name: "currency", label: "Currency", value: value.currency || "KES" })}
      </div>
      <div class="lf-row">
        ${textField({ name: "timezone", label: "Timezone", value: value.timezone || "Africa/Nairobi" })}
        ${textField({ name: "data_retention_days", label: "Data retention (days)", type: "number", value: value.data_retention_days || 365, min: 1, max: 3650 })}
      </div>
    </div>
    <div class="lf-form-section">
      <div class="lf-form-section-title">Regional behaviour</div>
      <p class="lf-hint">Currency and timezone are displayed in reports. Data retention is a policy target; LeadForge never deletes records silently.</p>
    </div>
    ${saveBar()}
  </form>`;
}

function appearanceSection(settings) {
  const current = document.documentElement.getAttribute("data-theme") || settings.settings?.theme || "midnight";
  return `<div class="lf-form lf-settings-form">
    <div class="lf-form-section">
      <div class="lf-form-section-title">Theme</div>
      <p class="lf-hint">All three LeadForge themes are fully supported. The choice is stored in this browser and saved to settings for reference.</p>
      <div class="lf-theme-cards">
        ${THEMES.map((theme) => `<button type="button" class="lf-theme-card${current === theme.id ? " is-active" : ""}" data-settings-theme="${theme.id}">
          <span class="lf-theme-preview lf-theme-preview--${theme.id}"><i></i><i></i><i></i></span>
          <strong>${escapeText(theme.label)}</strong>
          <span>${escapeText(THEME_COPY[theme.id] || "")}</span>
          ${current === theme.id ? badge("Active", "accent") : ""}
        </button>`).join("")}
      </div>
    </div>
    <div class="lf-inline-note">Theme persistence uses local storage. If storage is blocked, Midnight remains the safe default and the interface is still fully usable.</div>
  </div>`;
}

function aiSection(settings) {
  const value = settings.settings || {};
  return `<form class="lf-form lf-settings-form" id="settings-ai">${formError()}
    <div class="lf-form-section">
      <div class="lf-form-section-title">AI provider</div>
      <div class="lf-row">
        <label class="lf-field"><span class="lf-label">Provider</span>
          <select class="lf-select" name="llm_provider" id="llm-provider-select">
            <option value="openai"${value.llm_provider === "openai" ? " selected" : ""}>OpenAI</option>
            <option value="opencode"${value.llm_provider === "opencode" ? " selected" : ""}>OpenCode — pay-as-you-go</option>
            <option value="opencode_go"${value.llm_provider === "opencode_go" ? " selected" : ""}>OpenCode Go — subscription</option>
          </select>
          <span class="lf-hint">OpenCode uses an OpenAI-compatible endpoint. Use the key created in OpenCode Console. If you have a Go subscription, choose “OpenCode Go” — the pay-as-you-go URL bills your balance, not your Go allowance.</span>
        </label>
        ${textField({ name: "discovery_model", label: "Discovery model", value: value.discovery_model || "gpt-4o", hint: "For DeepSeek V4.1 Flash use deepseek-v4.1-flash." })}
      </div>
      <div class="lf-provider-strip">${Object.entries(settings.providers || {}).map(([key, provider]) => `<span class="lf-provider-pill"><span class="lf-dot ${provider.configured ? "is-on" : "is-off"}"></span><strong>${escapeText(provider.label)}</strong> ${provider.configured ? "ready" : "not configured"}</span>`).join("")}</div>
    </div>
    <div class="lf-form-section">
      <div class="lf-form-section-title">Provider credentials</div>
      <div class="lf-row">
        ${secretField(settings, "openai_api_key", "OpenAI API key", "Used when the provider is OpenAI.")}
        ${secretField(settings, "opencode_api_key", "OpenCode API key", "oc_sk_… key from OpenCode Console. Used for both OpenCode pay-as-you-go and Go.")}
      </div>
      ${secretField(settings, "anthropic_api_key", "Anthropic API key (legacy)", "Retained for legacy pipeline compatibility only.")}
    </div>
    <div class="lf-form-section">
      <div class="lf-form-section-title">OpenAI-compatible base URLs</div>
      <div class="lf-row">
        ${textField({ name: "openai_base_url", label: "OpenAI base URL", value: value.openai_base_url || "https://api.openai.com/v1" })}
        ${textField({ name: "opencode_base_url", label: "OpenCode pay-as-you-go base URL", value: value.opencode_base_url || "https://opencode.ai/inference/openai/v1" })}
      </div>
      ${textField({ name: "opencode_go_base_url", label: "OpenCode Go base URL", value: value.opencode_go_base_url || "https://opencode.ai/inference/go/openai/v1", hint: "The app appends /chat/completions. Pay-as-you-go: https://opencode.ai/inference/openai/v1. Go: https://opencode.ai/inference/go/openai/v1." })}
    </div>
    <div class="lf-form-section">
      <div class="lf-form-section-title">Models and generation</div>
      <div class="lf-row">
        ${textField({ name: "pitch_model", label: "Pitch model", value: value.pitch_model || "gpt-4o-mini", hint: "Use deepseek-v4.1-flash with OpenCode." })}
        ${textField({ name: "enrichment_model", label: "Enrichment model", value: value.enrichment_model || "gpt-4o-mini" })}
      </div>
      <div class="lf-actions"><button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" id="use-opencode-deepseek">Use DeepSeek V4.1 Flash for all models</button><span class="lf-hint">Sets the three model fields to <code>deepseek-v4.1-flash</code>.</span></div>
      <div class="lf-row">
        ${textField({ name: "llm_temperature", label: "Temperature", type: "number", value: value.llm_temperature ?? 0.3, min: 0, max: 1, step: 0.05 })}
        ${textField({ name: "llm_max_tokens", label: "Maximum tokens", type: "number", value: value.llm_max_tokens || 8000, min: 256, max: 32000, hint: "Reasoning models such as DeepSeek V4.1 Flash need a larger budget. 8000 is the default; use 12000+ for ten-business JSON runs." })}
      </div>
      <div class="lf-row">
        ${textField({ name: "llm_timeout_seconds", label: "Request timeout (seconds)", type: "number", value: value.llm_timeout_seconds || 120, min: 1, max: 300, hint: "Reasoning models can take 30-90 seconds. The default is 120." })}
        ${textField({ name: "llm_max_retries", label: "Retries", type: "number", value: value.llm_max_retries ?? 2, min: 0, max: 5 })}
      </div>
      <div class="lf-row">
        ${textField({ name: "llm_requests_per_minute", label: "Request limit per minute (0 = unlimited)", type: "number", value: value.llm_requests_per_minute ?? 0, min: 0, max: 600 })}
        ${textField({ name: "enrichment_concurrency", label: "Enrichment concurrency", type: "number", value: value.enrichment_concurrency || 4, min: 1, max: 16 })}
      </div>
    </div>
    <div class="lf-form-section">
      <div class="lf-form-section-title">Web-search fallback order</div>
      <div class="lf-checkbox-row">${["serper", "brightdata", "google_places", "csv"].map((provider) => `<label class="lf-check"><input type="checkbox" name="fallback_chain" value="${provider}"${(value.fallback_chain || []).includes(provider) ? " checked" : ""}><span>${titleCase(provider)}</span></label>`).join("")}</div>
      <p class="lf-hint">AI research uses the provider selected above. These checkboxes control which web-search sources are tried when no AI provider is used or when a campaign has no explicit sources. Failures are reported, not replaced with invented results.</p>
    </div>
    <div class="lf-form-section">
      <div class="lf-form-section-title">Test connection</div>
      <div class="lf-actions"><button type="button" class="lf-btn lf-btn--sm" data-test-provider="openai">Test OpenAI</button><button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-test-provider="opencode">Test OpenCode</button><button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-test-provider="opencode_go">Test OpenCode Go</button><button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-test-provider="serper">Test Serper</button><button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-test-provider="brightdata">Test Bright Data</button><button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-test-provider="google_places">Test Google Places</button></div>
      <div class="lf-provider-test" id="settings-provider-test"></div>
    </div>
    ${saveBar("Save AI configuration")}
  </form>`;
}

function discoverySection(settings) {
  const value = settings.settings || {};
  return `<form class="lf-form lf-settings-form" id="settings-discovery">${formError()}
    <div class="lf-form-section">
      <div class="lf-form-section-title">Discovery provider</div>
      <div class="lf-row">
        <label class="lf-field"><span class="lf-label">Primary discovery provider</span><select class="lf-select" name="discovery_provider">${["openai", "serper", "brightdata", "google_places", "csv"].map((provider) => `<option value="${provider}"${value.discovery_provider === provider ? " selected" : ""}>${titleCase(provider)}</option>`).join("")}</select></label>
        <label class="lf-field"><span class="lf-label">Enabled fallbacks</span>
          <div class="lf-checkbox-row">${["serper", "brightdata", "google_places", "csv"].map((provider) => `<label class="lf-check"><input type="checkbox" name="fallback_chain" value="${provider}"${(value.fallback_chain || []).includes(provider) ? " checked" : ""}><span>${titleCase(provider)}</span></label>`).join("")}</div>
        </label>
      </div>
    </div>
    <div class="lf-form-section">
      <div class="lf-form-section-title">Source credentials</div>
      <div class="lf-row">
        ${secretField(settings, "serper_api_key", "Serper API key", "Google-style web search results.")}
        ${secretField(settings, "brightdata_api_key", "Bright Data API key", "Map and business listing discovery.")}
      </div>
      <div class="lf-row">
        ${secretField(settings, "brightdata_zone", "Bright Data zone", "Required with the Bright Data key.")}
        ${secretField(settings, "google_places_api_key", "Google Places API key", "Places listings where enabled.")}
      </div>
      ${secretField(settings, "hunter_api_key", "Hunter.io API key (optional)", "Contact discovery only when explicitly enabled.")}
    </div>
    <div class="lf-form-section">
      <div class="lf-form-section-title">Enrichment capabilities</div>
      ${switchField({ name: "enable_website_enrichment", title: "Website enrichment", checked: value.enable_website_enrichment !== false })}
      ${switchField({ name: "enable_contact_finder", title: "Contact finder", checked: value.enable_contact_finder !== false })}
      ${switchField({ name: "enable_signal_collector", title: "Signal collector", checked: value.enable_signal_collector !== false })}
      ${switchField({ name: "smtp_mx_check", title: "SMTP / MX email checks", checked: value.smtp_mx_check !== false })}
      ${switchField({ name: "hunter_enabled", title: "Use Hunter.io", checked: Boolean(value.hunter_enabled) })}
    </div>
    ${saveBar("Save discovery sources")}
  </form>`;
}

function emailSection(settings) {
  const value = settings.settings || {};
  return `<form class="lf-form lf-settings-form" id="settings-email">${formError()}
    <div class="lf-form-section">
      <div class="lf-form-section-title">Sender identity</div>
      <div class="lf-row">
        ${textField({ name: "sender_name", label: "Sender name", value: value.sender_name || "" })}
        ${textField({ name: "sender_email", label: "Sender email", type: "email", value: value.sender_email || "" })}
      </div>
      ${textareaField({ name: "email_signature", label: "Email signature", value: value.email_signature || "", rows: 4 })}
    </div>
    <div class="lf-form-section">
      <div class="lf-form-section-title">Outreach defaults</div>
      <div class="lf-row">
        <label class="lf-field"><span class="lf-label">Default tone</span><select class="lf-select" name="default_outreach_tone">${["concise", "consultative", "direct", "warm"].map((tone) => `<option value="${tone}"${value.default_outreach_tone === tone ? " selected" : ""}>${titleCase(tone)}</option>`).join("")}</select></label>
        ${textField({ name: "daily_send_limit", label: "Daily send limit", type: "number", value: value.daily_send_limit || 50, min: 1, max: 1000 })}
      </div>
      ${switchField({ name: "draft_only", title: "Draft only", description: "LeadForge generates drafts and never sends email, SMS, WhatsApp, or LinkedIn messages automatically.", checked: value.draft_only !== false })}
      ${switchField({ name: "suppression_check", title: "Enforce suppression checks", description: "Block outreach stages and drafts when a contact is suppressed.", checked: value.suppression_check !== false })}
    </div>
    ${saveBar("Save email settings")}
  </form>`;
}

function dataSection(info, backups) {
  return `<div class="lf-form lf-settings-form">
    <div class="lf-form-section">
      <div class="lf-form-section-title">Database information</div>
      <div class="lf-kv"><span>Database path</span><strong>${escapeText(info?.database?.path || "—")}</strong></div>
      <div class="lf-kv"><span>Size</span><strong>${formatNumber(Math.round((info?.database?.size_bytes || 0) / 1024))} KB</strong></div>
      <div class="lf-kv"><span>Schema version</span><strong>${formatNumber(info?.schema_version || 0)} / ${formatNumber(info?.latest_schema_version || 0)}</strong></div>
      <div class="lf-kv"><span>Integrity</span><strong>${escapeText(info?.database?.integrity || "unknown")}</strong></div>
    </div>
    <div class="lf-form-section">
      <div class="lf-form-section-title">Backup & restore</div>
      <div class="lf-actions"><button type="button" class="lf-btn lf-btn--primary lf-btn--sm" id="create-backup">Create backup now</button><button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" id="refresh-backups">Refresh list</button></div>
      <div class="lf-backup-list" id="backup-list">${backups.length ? backups.map((backup) => `<div class="lf-backup-row"><span><strong>${escapeText(backup.filename)}</strong><small>${formatNumber(Math.round(Number(backup.size_bytes || 0) / 1024))} KB · ${escapeText(backup.modified || "")}</small></span><button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-restore-backup="${escapeText(backup.filename)}">Restore</button></div>`).join("") : `<div class="lf-hint">No backups found. Create one before schema changes or bulk edits.</div>`}</div>
    </div>
    <div class="lf-form-section">
      <div class="lf-form-section-title">Export</div>
      <div class="lf-actions"><button type="button" class="lf-btn lf-btn--sm" id="data-export-accounts">Export accounts CSV</button><a class="lf-btn lf-btn--ghost lf-btn--sm" href="/reports">Reports archive</a></div>
      <p class="lf-hint">Uploaded knowledge files are stored privately under the application data directory and are never exposed through a public URL.</p>
    </div>
  </div>`;
}

function suppressionSection(suppressions) {
  return `<div class="lf-form lf-settings-form">
    <div class="lf-form-section">
      <div class="lf-form-section-title">Add suppression</div>
      <form class="lf-inline-form" id="suppression-form">${formError()}
        <div class="lf-row">${textField({ name: "email", label: "Email address", type: "email" })}${textField({ name: "domain", label: "Or domain", placeholder: "example.co.ke" })}</div>
        ${textField({ name: "reason", label: "Reason", placeholder: "Do not contact / bounced / requested removal" })}
        <button class="lf-btn lf-btn--primary lf-btn--sm" type="submit">Add suppression</button>
      </form>
    </div>
    <div class="lf-form-section">
      <div class="lf-form-section-title">Suppressed addresses (${formatNumber(suppressions.length)})</div>
      ${suppressions.length ? `<div class="lf-backup-list">${suppressions.map((item) => `<div class="lf-backup-row"><span><strong>${escapeText(item.email_norm || item.domain_norm)}</strong><small>${escapeText(item.reason || "No reason recorded")} · added ${escapeText(relativeTime(item.created_at))}</small></span><button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-delete-suppression="${escapeText(item.id)}">Remove</button></div>`).join("")}</div>` : `<div class="lf-hint">No suppressed addresses in this workspace.</div>`}
    </div>
  </div>`;
}

function notificationsSection(settings) {
  const value = settings.settings || {};
  return `<form class="lf-form lf-settings-form" id="settings-notifications">${formError()}
    <div class="lf-form-section">
      <div class="lf-form-section-title">Notification preferences</div>
      ${switchField({ name: "notify_campaign_complete", title: "Campaign completion", description: "Notify when a research job finishes and findings are ready.", checked: value.notify_campaign_complete !== false })}
      ${switchField({ name: "notify_research_failure", title: "Research failures", description: "Notify when provider calls fail or a job returns no usable results.", checked: value.notify_research_failure !== false })}
      ${switchField({ name: "notify_new_qualified", title: "New qualified opportunities", description: "Notify when an accepted finding passes the qualification threshold.", checked: value.notify_new_qualified !== false })}
      ${switchField({ name: "notify_follow_up", title: "Follow-up reminders", description: "Surface scheduled follow-ups on the overview and in notifications.", checked: value.notify_follow_up !== false })}
    </div>
    ${saveBar("Save notification settings")}
  </form>`;
}

function appSection(settings, info, pwaState = {}) {
  const versionState = info?.version_state || {};
  const version = info?.version || pwaState.serverVersion || "—";
  const previous = versionState.previous_version || "";
  const startupUpgraded = Boolean(versionState.startup_upgraded);
  const installed = Boolean(pwaState.installed || pwaState.standalone);
  const canInstall = Boolean(pwaState.canInstall);
  const standalone = Boolean(pwaState.standalone);
  const updateReady = Boolean(pwaState.updateAvailable);
  const pendingVersion = pwaState.pendingVersion || "";
  const appliedVersion = pwaState.appliedVersion || "—";
  const serverVersion = pwaState.serverVersion || version;
  const steps = pwaState.manualSteps || [];
  const installBadge = installed
    ? badge("Installed app", "success")
    : canInstall
      ? badge("Ready to install", "accent")
      : badge("Browser tab", "");
  const updateBadge = pwaState.updating
    ? badge("Updating…", "warning")
    : updateReady
      ? badge(pendingVersion ? `Update ${pendingVersion} ready` : "Update ready", "warning")
      : badge("Up to date", "success");
  const checked = pwaState.checkedAt ? relativeTime(pwaState.checkedAt) : "not checked yet";
  return `<div class="lf-form lf-settings-form" id="app-updates-section">
    <div class="lf-form-section">
      <div class="lf-app-brand">
        <img src="/assets/icons/leadforge-192.png" alt="LeadForge app icon" width="72" height="72">
        <div>
          <strong>LeadForge app</strong>
          <span>Installable PWA with a branded desktop, taskbar, Dock, and Home Screen shortcut.</span>
        </div>
      </div>
      <div class="lf-form-section-title lf-mt">Install on this device</div>
      <div class="lf-kv"><span>App status</span><strong>${installBadge}</strong></div>
      <div class="lf-kv"><span>Display mode</span><strong>${standalone ? "Standalone app window" : "Browser tab"}</strong></div>
      <div class="lf-kv"><span>Platform</span><strong>${escapeText(titleCase(pwaState.platform || "browser"))}</strong></div>
      <p class="lf-hint">If the browser did not add LeadForge to your desktop or taskbar automatically, install it here. The browser creates the shortcut with the LeadForge icon and opens the app in its own window.</p>
      ${installed ? `<div class="lf-inline-note"><strong>LeadForge is installed.</strong> Open it from your desktop, taskbar, Dock, or Home Screen. Installing again is not required.</div>` : `
        <div class="lf-actions">
          <button type="button" class="lf-btn lf-btn--primary lf-btn--sm" id="install-pwa" ${canInstall ? "" : "disabled"}>${icon("download", 14)} Install LeadForge</button>
          <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" id="pwa-instructions">Show manual install steps</button>
        </div>
        <div class="lf-inline-note" id="pwa-install-help" ${canInstall ? "hidden" : ""}>
          <strong>Manual install steps</strong>
          <ol class="lf-number-list">${steps.map((step) => `<li>${escapeText(step)}</li>`).join("")}</ol>
        </div>`}
    </div>

    <div class="lf-form-section">
      <div class="lf-form-section-title">Application update</div>
      <div class="lf-kv"><span>Server version</span><strong>${escapeText(serverVersion || "—")}</strong></div>
      <div class="lf-kv"><span>Applied app version</span><strong>${escapeText(appliedVersion)}</strong></div>
      <div class="lf-kv"><span>Update state</span><strong>${updateBadge}</strong></div>
      ${startupUpgraded && previous ? `<div class="lf-kv"><span>Startup upgrade</span><strong>${escapeText(previous)} → ${escapeText(version)}</strong></div>` : ""}
      <div class="lf-kv"><span>Last checked</span><strong>${escapeText(checked)}</strong></div>
      ${updateReady ? `<div class="lf-inline-note lf-inline-note--warning"><strong>Update available${pendingVersion ? `: ${escapeText(pendingVersion)}` : ""}.</strong> Nothing has been applied automatically. Click <strong>Update app now</strong> when you are ready. LeadForge will activate the new version and reload the app.</div>` : `<div class="lf-inline-note">LeadForge checks for updates on startup. When a new version is ready, a notification appears here and in the topbar; the update is only applied when you choose it.</div>`}
      <div class="lf-actions">
        <button type="button" class="lf-btn ${updateReady ? "lf-btn--primary" : "lf-btn--ghost"} lf-btn--sm" id="apply-pwa-update" ${updateReady && !pwaState.updating ? "" : "disabled"}>${icon("refresh", 14)} ${pwaState.updating ? "Updating…" : updateReady ? "Update app now" : "No update to apply"}</button>
        <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" id="check-pwa-update">Check for updates</button>
      </div>
      <div id="pwa-update-status" class="lf-provider-test">${pwaState.error ? `<div class="lf-inline-note lf-inline-note--warning">${escapeText(pwaState.error)}</div>` : ""}</div>
    </div>

    <div class="lf-form-section">
      <div class="lf-form-section-title">Release notes</div>
      <p class="lf-hint">LeadForge versions are generated from Conventional Commits by semantic-release and published as GitHub Releases.</p>
      <div class="lf-actions">
        <a class="lf-btn lf-btn--ghost lf-btn--sm" href="https://github.com/AbelShikanda/jobsearch/releases" target="_blank" rel="noreferrer">${icon("external", 14)} Open releases</a>
      </div>
    </div>
  </div>`;
}

function systemSection(info) {
  const counts = info?.counts || {};
  return `<div class="lf-form lf-settings-form">
    <div class="lf-form-section">
      <div class="lf-form-section-title">Application status</div>
      <div class="lf-kv"><span>Version</span><strong>${escapeText(info?.version || "—")}</strong></div>
      <div class="lf-kv"><span>Schema</span><strong>v${formatNumber(info?.schema_version || 0)} (latest ${formatNumber(info?.latest_schema_version || 0)})</strong></div>
      <div class="lf-kv"><span>Database integrity</span><strong>${escapeText(info?.database?.integrity || "unknown")}</strong></div>
      <div class="lf-kv"><span>Workspaces</span><strong>${formatNumber(info?.workspaces || 0)}</strong></div>
      <div class="lf-kv"><span>Python</span><strong>${escapeText(info?.python || "—")}</strong></div>
    </div>
    <div class="lf-form-section">
      <div class="lf-form-section-title">Provider health</div>
      <div class="lf-provider-strip">${Object.entries(info?.providers || {}).map(([key, provider]) => `<span class="lf-provider-pill"><span class="lf-dot ${provider.configured ? "is-on" : "is-off"}"></span><strong>${escapeText(provider.label || titleCase(key))}</strong>${provider.configured ? " ready" : " not configured"}</span>`).join("")}</div>
      <div class="lf-actions"><button type="button" class="lf-btn lf-btn--sm" data-test-provider="openai">Test OpenAI</button><button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-test-provider="opencode">Test OpenCode</button><button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-test-provider="opencode_go">Test OpenCode Go</button><button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-test-provider="serper">Test Serper</button><button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-test-provider="brightdata">Test Bright Data</button></div>
      <div class="lf-provider-test" id="settings-provider-test"></div>
    </div>
    <div class="lf-form-section">
      <div class="lf-form-section-title">Record counts</div>
      <div class="lf-count-grid">${Object.entries(counts).map(([key, value]) => `<div><strong>${formatNumber(value)}</strong><span>${escapeText(titleCase(key))}</span></div>`).join("")}</div>
    </div>
    <div class="lf-form-section">
      <div class="lf-form-section-title">Diagnostics log</div>
      <div class="lf-actions"><button type="button" class="lf-btn lf-btn--sm" id="load-logs">Load recent log lines</button></div>
      <pre class="lf-log-output" id="log-output">Log lines are loaded on demand.</pre>
    </div>
  </div>`;
}

function serverSection(info) {
  const server = info?.server || {};
  const url = server.url || `http://${server.host || "127.0.0.1"}:${server.port || 8000}`;
  return `<div class="lf-form lf-settings-form">
    <div class="lf-form-section">
      <div class="lf-form-section-title">Local server</div>
      <div class="lf-kv"><span>Status</span><strong>${server.running ? badge("Running", "success") : badge("Not reported", "warning")}</strong></div>
      <div class="lf-kv"><span>Address</span><strong><a href="${escapeText(url)}" target="_blank" rel="noreferrer">${escapeText(url)}</a></strong></div>
      <div class="lf-kv"><span>Process ID</span><strong>${server.pid ? escapeText(String(server.pid)) : "—"}</strong></div>
      <div class="lf-kv"><span>Started</span><strong>${escapeText(server.started_at ? relativeTime(server.started_at) : "—")}</strong></div>
      <div class="lf-kv"><span>Single-instance guard</span><strong>${server.single_instance ? badge("Enabled", "success") : badge("Unavailable", "warning")}</strong></div>
      <p class="lf-hint">Only one LeadForge server can run for this profile. Starting a second copy reuses the active instance instead of creating overlapping servers.</p>
    </div>
    <div class="lf-form-section">
      <div class="lf-form-section-title">Restart server</div>
      <p class="lf-hint">Use this after changing code, dependency versions, or when the UI reports stale data. The active process shuts down cleanly, then exactly one replacement starts on the same port. This page reconnects automatically.</p>
      <div class="lf-actions"><button type="button" class="lf-btn lf-btn--primary" id="restart-server">Restart LeadForge server</button></div>
      <div id="server-restart-status" class="lf-provider-test"></div>
    </div>
    <div class="lf-form-section">
      <div class="lf-form-section-title">If the server will not restart</div>
      <p class="lf-hint">Close the terminal window that launched LeadForge, then run <code>.\\venv\\Scripts\\python.exe web_app.py --open</code>. The single-instance guard will reuse an already-running server instead of starting another one.</p>
    </div>
  </div>`;
}

function legacySection(settings, flags, profile) {
  return `<div class="lf-form lf-settings-form">
    <div class="lf-form-section">
      <div class="lf-form-section-title">Legacy pipeline flags</div>
      <p class="lf-hint">These settings were migrated from the previous dashboard. They still control the retained job-search pipeline and its collectors. Secrets are managed above and are not shown here.</p>
      <form id="legacy-flags-form">${formError()}
        ${(flags?.groups || []).map((group) => `<details class="lf-advanced" ${group.group === "Collection sources" ? "open" : ""}><summary>${escapeText(group.group)}</summary><div class="lf-legacy-flags">${group.items.map((item) => {
          if (item.type === "secret") return `<div class="lf-kv"><span>${escapeText(item.label)}</span><strong>${item.configured ? badge("Set", "success") : badge("Not set", "warning")}</strong></div>`;
          if (item.type === "bool") return switchField({ name: `legacy_${item.key}`, title: item.label, description: item.help, checked: String(item.value).toLowerCase() === "true" });
          if (item.type === "list") return textareaField({ name: `legacy_${item.key}`, label: item.label, value: item.value || "", rows: 3, hint: item.help });
          return textField({ name: `legacy_${item.key}`, label: item.label, value: item.value ?? "", type: item.type === "int" ? "number" : "text", hint: item.help });
        }).join("")}</div></details>`).join("")}
        <div class="lf-form-actions"><button class="lf-btn lf-btn--primary" type="submit">Save legacy flags</button><button type="button" class="lf-btn lf-btn--ghost" id="reset-legacy-flags">Reset to defaults</button></div>
      </form>
    </div>
    <div class="lf-form-section">
      <div class="lf-form-section-title">Legacy profile & targeting</div>
      <form id="legacy-profile-form" class="lf-form">${formError()}
        <div class="lf-row">${textField({ name: "name", label: "Name", value: profile?.profile?.name || "" })}${textField({ name: "email", label: "Email", value: profile?.profile?.email || "" })}</div>
        ${textareaField({ name: "summary", label: "Professional summary", value: profile?.profile?.summary || "", rows: 3 })}
        ${textareaField({ name: "skills", label: "Skills (one per line)", value: (profile?.profile?.skills || []).join("\n"), rows: 3 })}
        ${textareaField({ name: "titles", label: "Target titles (one per line)", value: (profile?.profile?.titles || []).join("\n"), rows: 2 })}
        ${textareaField({ name: "highlights", label: "Achievements (one per line)", value: (profile?.profile?.highlights || []).join("\n"), rows: 2 })}
        <div class="lf-row">${textField({ name: "years", label: "Years of experience", type: "number", value: profile?.profile?.years || 0, min: 0 })}${textField({ name: "region", label: "Region / city", value: profile?.target?.region || "" })}</div>
        ${textareaField({ name: "search_terms", label: "Legacy search terms (one per line)", value: (profile?.target?.search_terms || []).join("\n"), rows: 2 })}
        <div class="lf-form-actions"><button class="lf-btn lf-btn--primary" type="submit">Save legacy profile</button></div>
      </form>
    </div>
    <div class="lf-form-section">
      <div class="lf-form-section-title">Legacy job pipeline</div>
      <p class="lf-hint">The old run controls are retained here for compatibility. New LeadForge discovery does not require this pipeline. Running it may call configured collectors.</p>
      <div class="lf-actions"><button type="button" class="lf-btn lf-btn--sm" id="legacy-run">Run legacy pipeline</button><button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" id="legacy-run-status">Refresh status</button></div>
      <pre class="lf-log-output" id="legacy-run-output">No legacy run has been started in this session.</pre>
    </div>
  </div>`;
}

function renderSection(section, ctx, settings, info, backups, suppressions, flags, profile, pwaState) {
  switch (section) {
    case "appearance": return appearanceSection(settings);
    case "ai-config": return aiSection(settings);
    case "discovery": return discoverySection(settings);
    case "email": return emailSection(settings);
    case "data": return dataSection(info, backups);
    case "suppression": return suppressionSection(suppressions);
    case "notifications": return notificationsSection(settings);
    case "app": return appSection(settings, info, pwaState);
    case "system": return systemSection(info);
    case "server": return serverSection(info);
    case "legacy": return legacySection(settings, flags, profile);
    default: return generalSection(settings, ctx);
  }
}

function collectSettingsForm(form, { withSecrets = false } = {}) {
  const values = new FormData(form);
  const settings = {};
  const secrets = {};
  const clear = [];
  const numeric = new Set([
    "llm_temperature", "llm_max_tokens", "llm_timeout_seconds", "llm_max_retries",
    "llm_requests_per_minute", "enrichment_concurrency", "data_retention_days",
    "daily_send_limit", "qualification_threshold", "fit_weight", "intent_weight",
    "signal_weight_hiring", "signal_weight_expansion", "signal_weight_technology",
    "signal_weight_news", "signal_freshness_days",
  ]);
  for (const [key, value] of values.entries()) {
    if (key.startsWith("secret_")) {
      if (value) secrets[key.slice(7)] = value;
      continue;
    }
    if (key.startsWith("clear_")) {
      if (value === "on") clear.push(key.slice(6));
      continue;
    }
    if (key === "fallback_chain") continue;
    if (["draft_only", "suppression_check", "enable_website_enrichment", "enable_contact_finder", "enable_signal_collector", "smtp_mx_check", "hunter_enabled", "notify_campaign_complete", "notify_research_failure", "notify_new_qualified", "notify_follow_up"].includes(key)) {
      settings[key] = true;
      continue;
    }
    settings[key] = numeric.has(key) ? Number(value) : value;
  }
  // Unchecked switches are absent from FormData.
  const switchKeys = ["draft_only", "suppression_check", "enable_website_enrichment", "enable_contact_finder", "enable_signal_collector", "smtp_mx_check", "hunter_enabled", "notify_campaign_complete", "notify_research_failure", "notify_new_qualified", "notify_follow_up"];
  for (const key of switchKeys) {
    if (form.querySelector(`[name="${key}"]`)) settings[key] = values.get(key) === "on";
  }
  if (form.querySelector('[name="fallback_chain"]')) {
    settings.fallback_chain = values.getAll("fallback_chain").map(String);
  }
  return { settings, secrets, clear_secrets: clear };
}

async function saveSettingsForm(form, ctx, options = {}) {
  const payload = collectSettingsForm(form, options);
  const button = form.querySelector('button[type="submit"]');
  if (button) button.disabled = true;
  try {
    const result = await ctx.api("/api/settings/global", { method: "POST", body: payload });
    ctx.state.settings = result.settings || ctx.state.settings;
    if (result.settings?.date_format) {
      try {
        window.localStorage.setItem("lf-date-format", result.settings.date_format);
      } catch (error) {
        /* Formatting preference is optional. */
      }
    }
    return result;
  } finally {
    if (button) button.disabled = false;
  }
}

async function loadSystemData(ctx) {
  return Promise.all([
    ctx.api("/api/system/info"),
    ctx.api("/api/system/backups").catch(() => ({ backups: [] })),
    ctx.api("/api/suppressions").catch(() => ({ suppressions: [] })),
  ]);
}

export async function renderSettings(root, ctx) {
  const params = queryParams();
  const section = params.get("section") || "general";
  root.innerHTML = loadingBlock("Loading settings", 3);
  let settings, info, backups, suppressions;
  try {
    [settings, [info, backups, suppressions]] = await Promise.all([
      ctx.api("/api/settings/global"),
      loadSystemData(ctx),
    ]);
  } catch (error) {
    root.innerHTML = errorBlock("Settings could not load", error.message);
    root.querySelector("[data-retry]")?.addEventListener("click", () => renderSettings(root, ctx), { once: true });
    return;
  }
  let flags = null, profile = null;
  if (section === "legacy") {
    [flags, profile] = await Promise.all([
      ctx.api("/api/legacy/flags").catch(() => null),
      ctx.api("/api/legacy/profile").catch(() => null),
    ]);
  }
  const sectionLabel = SECTIONS.find(([id]) => id === section)?.[1] || "General";
  if (section === "app") {
    await checkPwaUpdates().catch(() => null);
  }
  const pwaState = getPwaState();
  root.innerHTML = `
    ${pageHead({
      eyebrow: "Management",
      title: "Settings",
      subtitle: "Organised configuration for this local LeadForge instance. AI provider keys are administrative; research and review live under AI Intelligence.",
      actions: `<a class="lf-btn lf-btn--ghost lf-btn--sm" href="/intelligence">AI Intelligence</a><span class="lf-badge">${escapeText(ctx.workspace?.name || "Workspace")}</span>`,
      crumbs: [{ label: "Workspace", href: "/workspaces" }, { label: ctx.workspace?.name || "Workspace" }, { label: "Settings" }, { label: sectionLabel }],
    })}
    ${workspaceLine(ctx)}
    <div class="lf-settings-layout">
      ${settingsNav(section)}
      <div class="lf-settings-content">
        <div class="lf-settings-content-head"><h2>${escapeText(sectionLabel)}</h2><span class="lf-muted">${section === "ai-config" ? "Administrative provider configuration" : section === "legacy" ? "Migrated functionality from the previous dashboard" : section === "app" ? "Install the PWA and apply updates only when you choose" : "Applies to this workspace and application"}</span></div>
        ${renderSection(section, ctx, settings, info, backups.backups || [], suppressions.suppressions || [], flags, profile, pwaState)}
      </div>
    </div>`;

  // Theme cards.
  root.querySelectorAll("[data-settings-theme]").forEach((button) => {
    button.addEventListener("click", async () => {
      applyTheme(button.dataset.settingsTheme);
      root.querySelectorAll("[data-settings-theme]").forEach((node) => node.classList.toggle("is-active", node === button));
      try {
        await ctx.api("/api/settings/global", { method: "POST", body: { settings: { theme: button.dataset.settingsTheme } } });
      } catch (error) {
        showAlert(error.message);
      }
    });
  });

  // Server restart.
  root.querySelector("#restart-server")?.addEventListener("click", async () => {
    const confirmed = await showConfirm(
      "Restart the LeadForge server now? Any active research job keeps running in the database, but the browser connection will drop for a few seconds.",
      { title: "Restart server", okLabel: "Restart", cancelLabel: "Cancel" },
    );
    if (!confirmed) return;
    const status = root.querySelector("#server-restart-status");
    const previousStarted = info?.server?.started_at || "";
    if (status) {
      status.innerHTML = `<div class="lf-inline-note">Restarting… waiting for the replacement server.</div>`;
    }
    try {
      await ctx.api("/api/server/restart", { method: "POST", body: {} });
    } catch (error) {
      // The response may be lost while the old process shuts down.  The
      // polling loop below decides whether a replacement actually came up.
    }
    const deadline = Date.now() + 45000;
    while (Date.now() < deadline) {
      await new Promise((resolve) => window.setTimeout(resolve, 900));
      try {
        const response = await fetch("/api/server/info", { cache: "no-store" });
        if (!response.ok) continue;
        const payload = await response.json();
        const current = payload?.server || {};
        if (current.running && current.started_at && current.started_at !== previousStarted) {
          if (status) {
            status.innerHTML = `<div class="lf-inline-note">Server restarted. Reloading…</div>`;
          }
          window.setTimeout(() => window.location.reload(), 500);
          return;
        }
      } catch (error) {
        // Expected while the old server is down and the new one is binding.
      }
    }
    if (status) {
      status.innerHTML = `<div class="lf-inline-note lf-inline-note--warning">The server did not respond within 45 seconds. Check the terminal or <code>logs/server.log</code>, then start it manually.</div>`;
    }
  });

  // App installation and user-controlled updates.
  root.querySelector("#install-pwa")?.addEventListener("click", async () => {
    const snapshot = getPwaState();
    if (!snapshot.canInstall) {
      const help = root.querySelector("#pwa-install-help");
      if (help) help.hidden = false;
      return;
    }
    const choice = await promptPwaInstall();
    await renderSettings(root, ctx);
    if (choice?.outcome === "accepted") {
      toast("LeadForge install requested. Confirm in your browser.", "success");
    }
  });
  root.querySelector("#pwa-instructions")?.addEventListener("click", () => {
    const help = root.querySelector("#pwa-install-help");
    if (help) help.hidden = !help.hidden;
  });
  root.querySelector("#check-pwa-update")?.addEventListener("click", async () => {
    const button = root.querySelector("#check-pwa-update");
    const status = root.querySelector("#pwa-update-status");
    if (button) button.disabled = true;
    if (status) status.innerHTML = `<span class="lf-hint">Checking for updates…</span>`;
    const snapshot = await checkPwaUpdates();
    await renderSettings(root, ctx);
    if (snapshot.error) {
      toast(snapshot.error, "danger");
    } else if (snapshot.updateAvailable) {
      toast(`Update ${snapshot.pendingVersion || ""} is ready. Apply it when you choose.`, "info");
    } else {
      toast("LeadForge is up to date.", "success");
    }
  });
  root.querySelector("#apply-pwa-update")?.addEventListener("click", async () => {
    const snapshot = getPwaState();
    if (!snapshot.updateAvailable) return;
    const confirmed = await showConfirm(
      "Apply the update now and reload LeadForge? Any unsaved changes on this page will be lost.",
      {
        title: "Update LeadForge",
        okLabel: "Update app now",
        cancelLabel: "Not now",
        kind: "info",
      },
    );
    if (!confirmed) return;
    const status = root.querySelector("#pwa-update-status");
    if (status) status.innerHTML = `<div class="lf-inline-note">Applying the update and reloading…</div>`;
    await applyPwaUpdate();
  });

  // Settings forms.
  for (const formId of ["settings-general", "settings-ai", "settings-discovery", "settings-email", "settings-notifications"]) {
    const form = root.querySelector(`#${formId}`);
    if (!form) continue;
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      try {
        await saveSettingsForm(form, ctx);
        await ctx.refreshShell();
        showAlert("Settings saved.");
      } catch (error) {
        showFormError(form, error.message);
      }
    });
  }

  root.querySelector("#use-opencode-deepseek")?.addEventListener("click", () => {
    const form = root.querySelector("#settings-ai");
    for (const name of ["discovery_model", "pitch_model", "enrichment_model"]) {
      const input = form?.querySelector(`[name="${name}"]`);
      if (input) input.value = "deepseek-v4.1-flash";
    }
  });

  // Provider tests.
  root.querySelectorAll("[data-test-provider]").forEach((button) => {
    button.addEventListener("click", async () => {
      const box = root.querySelector("#settings-provider-test");
      button.disabled = true;
      if (box) box.innerHTML = `<span class="lf-hint">Testing ${escapeText(titleCase(button.dataset.testProvider))}…</span>`;
      try {
        const result = await ctx.api("/api/settings/provider/test", { method: "POST", body: { provider: button.dataset.testProvider }, timeout: 45000 });
        if (box) box.innerHTML = `<div class="lf-inline-note ${result.ok ? "" : "lf-inline-note--warning"}">${escapeText(result.message || (result.ok ? "Provider responded." : "Provider unavailable."))}${result.errors?.[0]?.message ? `<br>${escapeText(result.errors[0].message)}` : ""}</div>`;
      } catch (error) {
        if (box) box.innerHTML = `<div class="lf-inline-note lf-inline-note--warning">${escapeText(error.message)}</div>`;
      } finally {
        button.disabled = false;
      }
    });
  });

  // Data management.
  root.querySelector("#create-backup")?.addEventListener("click", async () => {
    try {
      const result = await ctx.api("/api/system/backup", { method: "POST", body: {} });
      showAlert(`Backup created: ${result.backup}`);
      await renderSettings(root, { ...ctx, state: ctx.state });
    } catch (error) {
      showAlert(error.message);
    }
  });
  root.querySelector("#refresh-backups")?.addEventListener("click", () => renderSettings(root, ctx));
  root.querySelectorAll("[data-restore-backup]").forEach((button) => {
    button.addEventListener("click", async () => {
      const confirmed = await showConfirm(
        `Restore “${button.dataset.restoreBackup}”? A safety backup of the current database will be created first.`,
        { title: "Restore backup", okLabel: "Restore", kind: "warning" },
      );
      if (!confirmed) return;
      try {
        const result = await ctx.api("/api/system/restore", { method: "POST", body: { filename: button.dataset.restoreBackup }, timeout: 60000 });
        showAlert(`Restored ${result.restored}. Safety backup: ${result.pre_restore_backup}`);
        await renderSettings(root, ctx);
      } catch (error) {
        showAlert(error.message);
      }
    });
  });
  root.querySelector("#data-export-accounts")?.addEventListener("click", async () => {
    try {
      const payload = await ctx.api("/api/accounts/export?");
      downloadFile(payload.filename, payload.csv);
    } catch (error) {
      showAlert(error.message);
    }
  });

  // Suppressions.
  root.querySelector("#suppression-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    try {
      await ctx.api("/api/suppressions", { method: "POST", body: { email: values.get("email"), domain: values.get("domain"), reason: values.get("reason") } });
      await renderSettings(root, ctx);
    } catch (error) {
      showFormError(form, error.message);
    }
  });
  root.querySelectorAll("[data-delete-suppression]").forEach((button) => {
    button.addEventListener("click", async () => {
      const confirmed = await showConfirm("Remove this suppression? Future outreach checks will no longer block it.", {
        title: "Remove suppression", okLabel: "Remove", kind: "warning",
      });
      if (!confirmed) return;
      try {
        await ctx.api(`/api/suppressions/${encodeURIComponent(button.dataset.deleteSuppression)}`, { method: "DELETE" });
        await renderSettings(root, ctx);
      } catch (error) {
        showAlert(error.message);
      }
    });
  });

  // System logs.
  root.querySelector("#load-logs")?.addEventListener("click", async () => {
    const output = root.querySelector("#log-output");
    output.textContent = "Loading…";
    try {
      const payload = await ctx.api("/api/system/logs?limit=300");
      output.textContent = payload.lines?.length ? payload.lines.join("\n") : "No log lines recorded yet.";
    } catch (error) {
      output.textContent = error.message;
    }
  });

  // Legacy flags/profile/run.
  const flagsForm = root.querySelector("#legacy-flags-form");
  flagsForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = new FormData(flagsForm);
    const overrides = {};
    for (const [key, value] of values.entries()) {
      if (!key.startsWith("legacy_")) continue;
      overrides[key.slice(7)] = value;
    }
    for (const group of flags?.groups || []) {
      for (const item of group.items || []) {
        if (item.type === "bool") {
          overrides[item.key] = values.get(`legacy_${item.key}`) === "on" ? "true" : "false";
        }
      }
    }
    try {
      await ctx.api("/api/legacy/flags", { method: "POST", body: { overrides } });
      showAlert("Legacy flags saved.");
    } catch (error) {
      showFormError(flagsForm, error.message);
    }
  });
  root.querySelector("#reset-legacy-flags")?.addEventListener("click", async () => {
    const confirmed = await showConfirm("Reset every legacy pipeline flag to the config.py default?", {
      title: "Reset legacy flags", okLabel: "Reset flags", kind: "warning",
    });
    if (!confirmed) return;
    try {
      await ctx.api("/api/legacy/flags/reset", { method: "POST", body: {} });
      await renderSettings(root, ctx);
    } catch (error) {
      showAlert(error.message);
    }
  });
  const profileForm = root.querySelector("#legacy-profile-form");
  profileForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = new FormData(profileForm);
    const split = (value) => String(value || "").split("\n").map((item) => item.trim()).filter(Boolean);
    try {
      await ctx.api("/api/legacy/profile", {
        method: "POST",
        body: {
          name: values.get("name"), email: values.get("email"),
          summary: values.get("summary"), skills: split(values.get("skills")),
          titles: split(values.get("titles")), highlights: split(values.get("highlights")),
          years: values.get("years"),
          target: { region: values.get("region"), search_terms: split(values.get("search_terms")) },
        },
      });
      showAlert("Legacy profile saved.");
    } catch (error) {
      showFormError(profileForm, error.message);
    }
  });
  root.querySelector("#legacy-run-status")?.addEventListener("click", async () => {
    const output = root.querySelector("#legacy-run-output");
    try {
      const payload = await ctx.api("/api/legacy/run/status");
      output.textContent = `running: ${payload.running}\nlast_run: ${payload.last_run || "—"}\nerror: ${payload.error || "—"}\n\n${(payload.logs || []).slice(-40).join("\n")}`;
    } catch (error) {
      output.textContent = error.message;
    }
  });
  root.querySelector("#legacy-run")?.addEventListener("click", async () => {
    const confirmed = await showConfirm(
      "Run the retained legacy job-search pipeline? This may call configured collectors and can take several minutes.",
      { title: "Run legacy pipeline", okLabel: "Run pipeline", kind: "warning" },
    );
    if (!confirmed) return;
    try {
      await ctx.api("/api/run", { method: "POST", body: { dry_run: false } });
      showAlert("Legacy pipeline started. Use Refresh status to follow its log.");
    } catch (error) {
      showAlert(error.message);
    }
  });
}
