/* Settings view. This is the Step 1 control surface for the AI engine and
   discovery providers. No secret value is ever rendered into the DOM. */
import { api } from "../lib/api.js";
import { el, esc, icon, qs, setBusy, toast } from "../lib/dom.js";
import { showConfirm } from "../lib/alert.js";
import { formatNumber } from "../lib/format.js";

const FALLBACK_KEYS = ["serper", "brightdata", "google_places", "csv"];

const PROVIDER_INFO = {
  openai: {
    label: "OpenAI",
    description: "Primary model provider for discovery, enrichment, and pitch drafting.",
  },
  serper: {
    label: "Serper",
    description: "Google search results for business discovery and signal research.",
  },
  brightdata: {
    label: "Bright Data",
    description: "Maps and search collection through your Bright Data zone.",
  },
  google_places: {
    label: "Google Places",
    description: "Business listings and location data for discovery.",
  },
  hunter: {
    label: "Hunter.io",
    description: "Optional contact enrichment. A website/contact finder still works without it.",
  },
  csv: {
    label: "Manual CSV import",
    description: "Always available. Import businesses from a CSV file in a later stage.",
  },
};

const STATUS_LABELS = {};

function setting(data, key, fallback = "") {
  const value = data?.settings?.[key];
  return value == null ? fallback : value;
}

function secret(data, key) {
  return data?.secrets?.[key] || { configured: false, preview: "" };
}

function provider(data, key) {
  return data?.providers?.[key] || { configured: false, label: PROVIDER_INFO[key]?.label || key };
}

function badgeFor(data, key) {
  const info = provider(data, key);
  const className = info.configured ? "lf-badge lf-badge--success" : "lf-badge";
  return `<span class="${className}">${info.configured ? "Configured" : "Not set"}</span>`;
}

function providerPill(data, key) {
  const info = provider(data, key);
  const dot = info.configured ? "lf-dot is-on" : "lf-dot is-off";
  return (
    `<span class="lf-provider-pill"><span class="${dot}"></span>` +
    `<strong>${esc(PROVIDER_INFO[key]?.label || info.label || key)}</strong>` +
    `<span>${info.configured ? "ready" : "not set"}</span></span>`
  );
}

function textField({
  name,
  label,
  value,
  type = "text",
  hint = "",
  placeholder = "",
  min = null,
  max = null,
  step = null,
  required = false,
  optional = false,
  autocomplete = "off",
}) {
  const attrs = [
    `class="lf-input"`,
    `id="field-${name}"`,
    `name="${name}"`,
    `type="${type}"`,
    `value="${esc(value)}"`,
    `placeholder="${esc(placeholder)}"`,
    `autocomplete="${autocomplete}"`,
    `spellcheck="false"`,
    required ? "required" : "",
    min !== null ? `min="${min}"` : "",
    max !== null ? `max="${max}"` : "",
    step !== null ? `step="${step}"` : "",
  ].filter(Boolean).join(" ");
  return `
    <div class="lf-field">
      <label class="lf-label" for="field-${name}">
        ${esc(label)}
        ${optional ? '<span class="lf-optional">optional</span>' : ""}
      </label>
      <input ${attrs}>
      ${hint ? `<div class="lf-hint">${hint}</div>` : ""}
    </div>`;
}

function secretField(state, key, label, placeholder, help = "") {
  const info = secret(state.data, key);
  const configured = Boolean(info.configured);
  const clearing = state.clearSecrets.has(key);
  const note = configured
    ? `Stored in <code class="lf-code">.env</code>${info.preview ? ` · ${esc(info.preview)}` : ""}`
    : "Not configured.";
  return `
    <div class="lf-field" data-secret-field="${key}">
      <label class="lf-label" for="secret-${key}">
        ${esc(label)} <span class="lf-optional">secret</span>
      </label>
      <div class="lf-secret-row">
        <input
          class="lf-input"
          id="secret-${key}"
          data-secret-input="${key}"
          type="password"
          autocomplete="new-password"
          spellcheck="false"
          placeholder="${configured ? "Configured — enter a new value to replace" : esc(placeholder)}"
        >
        <button
          type="button"
          class="lf-btn ${clearing ? "lf-btn--danger" : "lf-btn--ghost"}"
          data-clear-secret="${key}"
          ${configured ? "" : "disabled"}
        >${clearing ? "Undo clear" : "Clear"}</button>
      </div>
      <div class="lf-hint" data-secret-hint data-help="${esc(help)}">${note}${clearing ? " Will be removed when you save." : ""}${help ? ` ${esc(help)}` : ""}</div>
    </div>`;
}

function switchField(name, title, description, checked) {
  return `
    <label class="lf-switch">
      <input type="checkbox" name="${name}" ${checked ? "checked" : ""}>
      <span class="lf-switch-track" aria-hidden="true"></span>
      <span class="lf-switch-text">
        <span class="lf-switch-title">${esc(title)}</span>
        <span class="lf-switch-desc">${esc(description)}</span>
      </span>
    </label>`;
}

function providerBlock(state, key, secretKey, label, placeholder, help = "") {
  return `
    <div class="lf-provider-block">
      <div class="lf-provider-head">
        <div>
          <div class="lf-provider-name">${esc(label)}</div>
          <div class="lf-provider-meta">${esc(PROVIDER_INFO[key]?.description || "")}</div>
        </div>
        ${badgeFor(state.data, key)}
      </div>
      ${secretField(state, secretKey, "API key", placeholder, help)}
    </div>`;
}

function workspaceCard(workspace) {
  if (!workspace) {
    return `
      <section class="lf-card" id="workspace-card">
        <div class="lf-card-head">
          <div>
            <div class="lf-card-title">Workspace</div>
            <div class="lf-card-desc">Tenant boundary for every account and activity.</div>
          </div>
          <span class="lf-badge">Unavailable</span>
        </div>
        <div class="lf-card-body">
          <div class="lf-note lf-note--warning">${icon("alert", 15)}<span>The workspace summary could not be loaded. Settings can still be saved.</span></div>
        </div>
      </section>`;
  }
  return `
    <section class="lf-card" id="workspace-card">
      <div class="lf-card-head">
        <div>
          <div class="lf-card-title">Workspace</div>
          <div class="lf-card-desc">Tenant boundary for every account and activity.</div>
        </div>
        <span class="lf-badge lf-badge--accent">Local</span>
      </div>
      <div class="lf-card-body">
        <dl class="lf-kv">
          <dt>Name</dt><dd>${esc(workspace.name)}</dd>
          <dt>Slug</dt><dd><code class="lf-code">${esc(workspace.slug)}</code></dd>
          <dt>Currency</dt><dd>${esc(workspace.currency)}</dd>
          <dt>Timezone</dt><dd>${esc(workspace.timezone)}</dd>
          <dt>Accounts</dt><dd>${formatNumber(workspace.account_count || 0)}</dd>
          <dt>Workspace ID</dt><dd><code class="lf-code">${esc(workspace.id)}</code></dd>
        </dl>
        <div class="lf-note lf-note--info" style="margin-top:14px">
          ${icon("shield", 15)}
          <span>Every API request is scoped to this workspace. The server validates ownership before returning or changing tenant data.</span>
        </div>
      </div>
    </section>`;
}

function renderFallbackList(state, list) {
  list.replaceChildren();
  if (!state.fallbackChain.length) {
    list.append(
      el("li", { class: "lf-empty" }, [
        el("span", { class: "lf-empty-title", text: "No fallback providers" }),
        el("span", {
          text: "Add at least one provider, or use a manual CSV import in a later stage.",
        }),
      ]),
    );
    return;
  }

  state.fallbackChain.forEach((key, index) => {
    const info = PROVIDER_INFO[key] || { label: key };
    const up = el("button", {
      type: "button",
      class: "lf-icon-btn",
      title: "Move up",
      "aria-label": `Move ${info.label} up`,
      html: icon("up", 13),
      disabled: index === 0,
      on: {
        click: () => {
          if (index === 0) return;
          [state.fallbackChain[index - 1], state.fallbackChain[index]] = [
            state.fallbackChain[index],
            state.fallbackChain[index - 1],
          ];
          renderFallbackList(state, list);
          updateAddOptions(state);
        },
      },
    });
    const down = el("button", {
      type: "button",
      class: "lf-icon-btn",
      title: "Move down",
      "aria-label": `Move ${info.label} down`,
      html: icon("down", 13),
      disabled: index === state.fallbackChain.length - 1,
      on: {
        click: () => {
          if (index >= state.fallbackChain.length - 1) return;
          [state.fallbackChain[index + 1], state.fallbackChain[index]] = [
            state.fallbackChain[index],
            state.fallbackChain[index + 1],
          ];
          renderFallbackList(state, list);
          updateAddOptions(state);
        },
      },
    });
    const remove = el("button", {
      type: "button",
      class: "lf-icon-btn",
      title: "Remove",
      "aria-label": `Remove ${info.label}`,
      html: icon("x", 13),
      on: {
        click: () => {
          state.fallbackChain.splice(index, 1);
          renderFallbackList(state, list);
          updateAddOptions(state);
        },
      },
    });

    list.append(
      el("li", { class: "lf-order-item" }, [
        el("span", { class: "lf-order-index", text: String(index + 1) }),
        el("span", { class: "lf-order-name", text: info.label }),
        el("div", { class: "lf-order-controls" }, [up, down, remove]),
      ]),
    );
  });
}

function updateAddOptions(state) {
  const select = qs("#lf-add-provider");
  const add = qs("#lf-add-provider-btn");
  if (!select) return;
  const available = FALLBACK_KEYS.filter((key) => !state.fallbackChain.includes(key));
  select.replaceChildren();
  for (const key of available) {
    select.append(
      el("option", {
        value: key,
        text: PROVIDER_INFO[key]?.label || key,
      }),
    );
  }
  const empty = available.length === 0;
  select.disabled = empty;
  if (add) add.disabled = empty;
  select.setAttribute("aria-label", "Add fallback provider");
}

function renderLoading(root) {
  root.innerHTML = `
    <div class="lf-loading" aria-label="Loading settings" aria-busy="true">
      <div class="lf-skeleton"></div>
      <div class="lf-skeleton"></div>
      <div class="lf-skeleton"></div>
    </div>`;
}

function renderError(root, error) {
  root.innerHTML = `
    <div class="lf-error-box" role="alert">
      <div class="lf-error-title">Settings could not load</div>
      <p>${esc(error?.message || "The local server did not respond.")}</p>
      <button type="button" class="lf-btn" id="lf-settings-retry">${icon("refresh", 15)} Retry</button>
    </div>`;
  qs("#lf-settings-retry", root)?.addEventListener("click", () => renderSettings(root));
}

export async function renderSettings(root) {
  if (!root) return;
  renderLoading(root);

  let data;
  let workspaceData = null;
  try {
    const results = await Promise.all([
      api("/api/settings/global"),
      api("/api/workspaces").catch(() => null),
    ]);
    data = results[0];
    workspaceData = results[1];
  } catch (error) {
    renderError(root, error);
    return;
  }

  const currentWorkspace = workspaceData?.workspaces?.find(
    (item) => item.id === workspaceData.current_workspace_id,
  ) || workspaceData?.workspaces?.[0] || null;

  const workspaceName = qs("#lf-workspace-name");
  if (workspaceName && currentWorkspace) {
    workspaceName.textContent = currentWorkspace.name;
  }

  const state = {
    data,
    workspace: currentWorkspace,
    fallbackChain: Array.isArray(setting(data, "fallback_chain", []))
      ? [...setting(data, "fallback_chain", [])]
      : [],
    clearSecrets: new Set(),
  };

  root.innerHTML = buildMarkup(state);
  bindForm(root, state);
}

function buildMarkup(state) {
  const data = state.data;
  const openaiConfigured = provider(data, "openai").configured;
  return `
    <div class="lf-provider-strip">
      ${["openai", "serper", "brightdata", "google_places", "hunter"]
        .map((key) => providerPill(data, key))
        .join("")}
      <span class="lf-provider-pill"><span class="lf-dot is-on"></span><strong>CSV</strong><span>manual</span></span>
    </div>

    <form id="lf-settings-form" class="lf-form" novalidate>
      <div id="lf-form-error" class="lf-error-box" role="alert" hidden>
        <div class="lf-error-title">Settings were not saved</div>
        <div data-error-text></div>
      </div>

      <div class="lf-grid">
        <section class="lf-card lf-span-2">
          <div class="lf-card-head">
            <div>
              <div class="lf-card-title">${icon("spark", 16)} OpenAI</div>
              <div class="lf-card-desc">Primary model provider for discovery, enrichment, and pitch drafting.</div>
            </div>
            ${badgeFor(data, "openai")}
          </div>
          <div class="lf-card-body">
            ${!openaiConfigured ? `<div class="lf-note lf-note--warning" style="margin-bottom:16px">${icon("alert", 15)}<span>No OpenAI key is configured. You can save settings now and add the key when you are ready to test the connection.</span></div>` : ""}
            <div class="lf-form">
              ${secretField(
                state,
                "openai_api_key",
                "API key",
                "sk-…",
                "The key is written to .env and is never returned by the API.",
              )}
              ${textField({
                name: "openai_base_url",
                label: "API base URL",
                value: setting(data, "openai_base_url"),
                placeholder: "https://api.openai.com/v1",
                hint: "Use the default unless you run an OpenAI-compatible gateway.",
                required: true,
              })}
              <div class="lf-row">
                ${textField({
                  name: "discovery_model",
                  label: "Discovery model",
                  value: setting(data, "discovery_model"),
                  hint: "Default: gpt-4o",
                  required: true,
                })}
                ${textField({
                  name: "pitch_model",
                  label: "Pitch model",
                  value: setting(data, "pitch_model"),
                  hint: "Default: gpt-4o-mini",
                  required: true,
                })}
              </div>
              <div class="lf-row">
                ${textField({
                  name: "enrichment_model",
                  label: "Enrichment model",
                  value: setting(data, "enrichment_model"),
                  hint: "Contacts and signals",
                  required: true,
                })}
                ${textField({
                  name: "llm_timeout_seconds",
                  label: "Request timeout (seconds)",
                  value: setting(data, "llm_timeout_seconds"),
                  type: "number",
                  min: 1,
                  max: 180,
                  hint: "1–180 seconds",
                  required: true,
                })}
              </div>
              <div class="lf-row">
                ${textField({
                  name: "llm_max_retries",
                  label: "Retries",
                  value: setting(data, "llm_max_retries"),
                  type: "number",
                  min: 0,
                  max: 5,
                  hint: "0–5 bounded retries",
                  required: true,
                })}
                ${textField({
                  name: "enrichment_concurrency",
                  label: "Enrichment concurrency",
                  value: setting(data, "enrichment_concurrency"),
                  type: "number",
                  min: 1,
                  max: 16,
                  hint: "1–16 parallel jobs",
                  required: true,
                })}
              </div>
            </div>
          </div>
          <div class="lf-card-foot">
            <div class="lf-hint">Save the key first. The test uses the saved discovery model and a tiny request.</div>
            <button type="button" class="lf-btn" id="lf-test-llm">${icon("plug", 15)} Test connection</button>
          </div>
        </section>

        <section class="lf-card">
          <div class="lf-card-head">
            <div>
              <div class="lf-card-title">${icon("search", 16)} Discovery fallbacks</div>
              <div class="lf-card-desc">Tried in order when the primary AI path cannot find a business.</div>
            </div>
          </div>
          <div class="lf-card-body">
            <div class="lf-form">
              ${providerBlock(state, "serper", "serper_api_key", "Serper", "Serper API key")}
              ${providerBlock(state, "brightdata", "brightdata_api_key", "Bright Data", "Bright Data API key")}
              ${secretField(
                state,
                "brightdata_zone",
                "Bright Data zone",
                "Zone name",
                "Required for Bright Data requests.",
              )}
              ${providerBlock(state, "google_places", "google_places_api_key", "Google Places", "Google Places API key")}
              <div class="lf-provider-block">
                <div class="lf-provider-head">
                  <div>
                    <div class="lf-provider-name">Manual CSV import</div>
                    <div class="lf-provider-meta">${esc(PROVIDER_INFO.csv.description)}</div>
                  </div>
                  <span class="lf-badge">Available</span>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section class="lf-card">
          <div class="lf-card-head">
            <div>
              <div class="lf-card-title">${icon("settings", 16)} Enrichment</div>
              <div class="lf-card-desc">Controls used by later stages. Nothing is scraped in this stage.</div>
            </div>
          </div>
          <div class="lf-card-body">
            <div class="lf-form">
              ${switchField(
                "enable_website_enrichment",
                "Website enrichment",
                "Read public website pages to find contact and business details.",
                Boolean(setting(data, "enable_website_enrichment", true)),
              )}
              ${switchField(
                "enable_contact_finder",
                "Contact finder",
                "Look for publicly available decision-makers and contact details.",
                Boolean(setting(data, "enable_contact_finder", true)),
              )}
              ${switchField(
                "enable_signal_collector",
                "Signal collector",
                "Research hiring, expansion, technology, and news signals.",
                Boolean(setting(data, "enable_signal_collector", true)),
              )}
              ${switchField(
                "smtp_mx_check",
                "SMTP/MX email checks",
                "Check the domain has a mail exchanger before marking an address as deliverable.",
                Boolean(setting(data, "smtp_mx_check", true)),
              )}
              ${switchField(
                "hunter_enabled",
                "Use Hunter.io",
                "Optional. Requires a Hunter API key; other enrichment still works without it.",
                Boolean(setting(data, "hunter_enabled", false)),
              )}
              ${secretField(state, "hunter_api_key", "Hunter API key", "Hunter API key")}
            </div>
          </div>
        </section>

        <section class="lf-card lf-span-2">
          <div class="lf-card-head">
            <div>
              <div class="lf-card-title">${icon("up", 16)} Fallback order</div>
              <div class="lf-card-desc">The engine tries these providers from top to bottom. A provider without a key reports a clear error and is skipped.</div>
            </div>
          </div>
          <div class="lf-card-body">
            <ul class="lf-order-list" id="lf-fallback-list"></ul>
            <div class="lf-actions" style="margin-top:12px">
              <select class="lf-select" id="lf-add-provider" aria-label="Add fallback provider" style="max-width:250px"></select>
              <button type="button" class="lf-btn" id="lf-add-provider-btn">${icon("plus", 15)} Add provider</button>
            </div>
          </div>
        </section>

        ${workspaceCard(state.workspace)}

        <section class="lf-card">
          <div class="lf-card-head">
            <div>
              <div class="lf-card-title">${icon("info", 16)} Stage note</div>
              <div class="lf-card-desc">What this page does and does not do yet.</div>
            </div>
          </div>
          <div class="lf-card-body">
            <div class="lf-note lf-note--info">
              ${icon("info", 15)}
              <span>This stage configures the engine and proves the OpenAI connection. Discovery, scoring, contact finding, and pitch generation are enabled in later stages. No email, SMS, WhatsApp, or LinkedIn message is ever sent automatically.</span>
            </div>
            <p class="lf-hint" style="margin-top:12px">The legacy job-search dashboard is still available at <a href="/">/</a> while the new workflow is built.</p>
          </div>
        </section>
      </div>

      <div class="lf-actions is-end" style="margin-top:6px">
        <button type="button" class="lf-btn lf-btn--ghost" id="lf-reset-settings">${icon("refresh", 15)} Reset non-secret defaults</button>
        <button type="submit" class="lf-btn lf-btn--primary" id="lf-save-settings">${icon("check", 15)} Save settings</button>
      </div>
    </form>`;
}

function syncSecretField(field, key, state) {
  if (!field) return;
  const configured = Boolean(secret(state.data, key).configured);
  const clearing = state.clearSecrets.has(key);
  const button = qs(`[data-clear-secret="${key}"]`, field);
  const hint = qs("[data-secret-hint]", field);
  if (button) {
    button.disabled = !configured;
    button.textContent = clearing ? "Undo clear" : "Clear";
    button.classList.toggle("lf-btn--danger", clearing);
    button.classList.toggle("lf-btn--ghost", !clearing);
  }
  if (hint) {
    const info = secret(state.data, key);
    const base = configured
      ? `Stored in <code class="lf-code">.env</code>${info.preview ? ` · ${esc(info.preview)}` : ""}`
      : "Not configured.";
    const help = hint.dataset.help || "";
    hint.innerHTML = `${base}${clearing ? " Will be removed when you save." : ""}${help ? ` ${esc(help)}` : ""}`;
  }
}

function collectPayload(form, state) {
  const read = (name) => qs(`[name="${name}"]`, form);
  const number = (name) => {
    const value = read(name)?.value;
    return value === "" || value == null ? null : Number(value);
  };
  const settings = {
    llm_provider: "openai",
    openai_base_url: read("openai_base_url")?.value.trim() || "",
    discovery_model: read("discovery_model")?.value.trim() || "",
    pitch_model: read("pitch_model")?.value.trim() || "",
    enrichment_model: read("enrichment_model")?.value.trim() || "",
    llm_timeout_seconds: number("llm_timeout_seconds"),
    llm_max_retries: number("llm_max_retries"),
    enrichment_concurrency: number("enrichment_concurrency"),
    discovery_provider: "openai",
    fallback_chain: [...state.fallbackChain],
    enable_website_enrichment: Boolean(read("enable_website_enrichment")?.checked),
    enable_contact_finder: Boolean(read("enable_contact_finder")?.checked),
    enable_signal_collector: Boolean(read("enable_signal_collector")?.checked),
    smtp_mx_check: Boolean(read("smtp_mx_check")?.checked),
    hunter_enabled: Boolean(read("hunter_enabled")?.checked),
  };

  const secrets = {};
  for (const input of form.querySelectorAll("[data-secret-input]")) {
    const value = input.value.trim();
    if (value) secrets[input.dataset.secretInput] = value;
  }

  return {
    settings,
    secrets,
    clear_secrets: [...state.clearSecrets],
  };
}

function showFormError(form, message) {
  const box = qs("#lf-form-error", form);
  if (box) {
    box.hidden = false;
    const target = qs("[data-error-text]", box);
    if (target) target.textContent = message;
  }
  toast(message, "danger", 7000);
}

function bindForm(root, state) {
  const form = qs("#lf-settings-form", root);
  if (!form) return;

  const fallbackList = qs("#lf-fallback-list", root);
  if (fallbackList) renderFallbackList(state, fallbackList);
  updateAddOptions(state);

  qs("#lf-add-provider-btn", root)?.addEventListener("click", () => {
    const select = qs("#lf-add-provider", root);
    const key = select?.value;
    if (!key || state.fallbackChain.includes(key)) return;
    state.fallbackChain.push(key);
    renderFallbackList(state, fallbackList);
    updateAddOptions(state);
  });

  for (const field of form.querySelectorAll("[data-secret-field]")) {
    const key = field.dataset.secretField;
    qs(`[data-clear-secret="${key}"]`, field)?.addEventListener("click", () => {
      if (secret(state.data, key).configured && !state.clearSecrets.has(key)) {
        state.clearSecrets.add(key);
      } else {
        state.clearSecrets.delete(key);
      }
      syncSecretField(field, key, state);
    });
    qs(`[data-secret-input="${key}"]`, field)?.addEventListener("input", (event) => {
      if (event.target.value.trim() && state.clearSecrets.has(key)) {
        state.clearSecrets.delete(key);
        syncSecretField(field, key, state);
      }
    });
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const saveButton = qs("#lf-save-settings", form);
    const errorBox = qs("#lf-form-error", form);
    if (errorBox) errorBox.hidden = true;
    setBusy(saveButton, true, "Saving…");
    try {
      const payload = collectPayload(form, state);
      const result = await api("/api/settings/global", {
        method: "POST",
        body: payload,
        timeout: 30000,
      });
      state.data = { ...state.data, ...result };
      state.clearSecrets.clear();
      renderSettings(root);
      toast("Settings saved. Secrets are stored only in .env.", "success");
    } catch (error) {
      setBusy(saveButton, false);
      showFormError(form, error.message || "Could not save settings.");
    }
  });

  qs("#lf-test-llm", root)?.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    const model = qs('[name="discovery_model"]', form)?.value.trim() || "";
    setBusy(button, true, "Testing…");
    try {
      const result = await api("/api/settings/llm/test", {
        method: "POST",
        body: { model },
        timeout: 45000,
      });
      toast(
        `Connected to ${result.model || model} in ${formatNumber(result.latency_ms || 0)} ms.`,
        "success",
        6500,
      );
      renderSettings(root);
    } catch (error) {
      setBusy(button, false);
      toast(error.message || "The connection test failed.", "danger", 8000);
    }
  });

  qs("#lf-reset-settings", root)?.addEventListener("click", async (event) => {
    const confirmed = await showConfirm(
      "Reset non-secret settings to their defaults? Secrets in .env are not changed.",
      { title: "Reset settings", okLabel: "Reset settings", kind: "warning" },
    );
    if (!confirmed) return;
    const button = event.currentTarget;
    setBusy(button, true, "Resetting…");
    try {
      await api("/api/settings/global", {
        method: "POST",
        body: { reset: true },
        timeout: 30000,
      });
      renderSettings(root);
      toast("Non-secret settings reset to defaults.", "success");
    } catch (error) {
      setBusy(button, false);
      toast(error.message || "Could not reset settings.", "danger");
    }
  });
}
