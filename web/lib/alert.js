/* LeadForge alert module. Replaces native browser alert() with a themed,
   accessible, queued dialog that never blocks the main thread. */
import { esc, icon } from "./dom.js";

const queue = [];
let active = null;

const KINDS = {
  info: { icon: "info", tone: "accent", defaultTitle: "Notice" },
  success: { icon: "check", tone: "success", defaultTitle: "Done" },
  warning: { icon: "alert", tone: "warning", defaultTitle: "Attention" },
  danger: { icon: "alert", tone: "danger", defaultTitle: "Something went wrong" },
};

function guessKind(message) {
  const text = String(message || "").toLowerCase();
  if (/(\bfailed\b|\berror\b|\bcould not\b|\bunable\b|\binvalid\b|\brequired\b|\bnot found\b|\bsuppressed\b)/.test(text)) {
    return "danger";
  }
  if (/(\bsaved\b|\bcreated\b|\brestored\b|\bcomplete\b|\bupdated\b|\bsuccess\b|\badded\b)/.test(text)) {
    return "success";
  }
  return "info";
}

function next() {
  if (active || !queue.length) return;
  active = queue.shift();
  active.render();
}

function closeActive(value) {
  if (!active) return;
  const current = active;
  active = null;
  current.overlay.remove();
  document.removeEventListener("keydown", current.onKey);
  current.resolve(value);
  // Show the next queued alert on the next frame so focus can settle.
  requestAnimationFrame(next);
}

function renderAlert(item) {
  const { message, options } = item;
  const kind = options.kind || guessKind(message);
  const meta = KINDS[kind] || KINDS.info;
  const overlay = document.createElement("div");
  overlay.className = "lf-alert-backdrop";
  overlay.innerHTML = `<div class="lf-alert lf-alert--${kind}" role="alertdialog" aria-modal="true" aria-labelledby="lf-alert-title" aria-describedby="lf-alert-body">
    <div class="lf-alert-icon">${icon(meta.icon, 22)}</div>
    <div class="lf-alert-main">
      <h2 id="lf-alert-title">${esc(options.title || meta.defaultTitle)}</h2>
      <div class="lf-alert-body" id="lf-alert-body">${esc(String(message || ""))}</div>
      ${options.detail ? `<div class="lf-alert-detail">${esc(options.detail)}</div>` : ""}
      <div class="lf-alert-actions">
        ${options.confirm ? `<button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-alert-cancel>${esc(options.cancelLabel || "Cancel")}</button>` : ""}
        <button type="button" class="lf-btn lf-btn--primary lf-btn--sm" data-alert-ok>${esc(options.okLabel || "OK")}</button>
      </div>
    </div>
  </div>`;
  document.body.append(overlay);

  const ok = overlay.querySelector("[data-alert-ok]");
  const cancel = overlay.querySelector("[data-alert-cancel]");
  const dismissValue = options.confirm ? false : true;
  const onKey = (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      closeActive(dismissValue);
    } else if (event.key === "Enter") {
      event.preventDefault();
      closeActive(true);
    }
  };
  document.addEventListener("keydown", onKey);
  overlay.addEventListener("click", (event) => {
    if (event.target === overlay) closeActive(dismissValue);
  });
  ok?.addEventListener("click", () => closeActive(true));
  cancel?.addEventListener("click", () => closeActive(false));
  window.setTimeout(() => ok?.focus(), 20);

  item.overlay = overlay;
  item.onKey = onKey;
}

/**
 * Show a themed alert. Returns a promise resolved when the user dismisses it.
 * Calls are queued, so several asynchronous errors never stack on top of each
 * other or replace an important message silently.
 */
export function showAlert(message, options = {}) {
  return new Promise((resolve) => {
    queue.push({
      message,
      options: options || {},
      resolve,
      overlay: null,
      onKey: null,
      render() {
        renderAlert(this);
      },
    });
    next();
  });
}

/**
 * Show a themed confirmation dialog. Resolves true when confirmed and false
 * when cancelled, dismissed with Escape, or clicked outside.
 */
export function showConfirm(message, options = {}) {
  return new Promise((resolve) => {
    queue.push({
      message,
      options: { kind: "warning", title: "Please confirm", okLabel: "Continue", ...options, confirm: true },
      resolve,
      overlay: null,
      onKey: null,
      render() {
        renderAlert(this);
      },
    });
    next();
  });
}

/**
 * Show a themed input dialog. Resolves the entered string on submit, or null
 * when cancelled, dismissed with Escape, or clicked outside.
 */
export function showPrompt(message, options = {}) {
  return new Promise((resolve) => {
    queue.push({
      message,
      options: {
        kind: "info", title: "Input needed", okLabel: "Save", ...options,
      },
      resolve,
      overlay: null,
      onKey: null,
      render() {
        renderPrompt(this);
      },
    });
    next();
  });
}

function renderPrompt(item) {
  const { message, options } = item;
  const field = options.multiline
    ? `<textarea class="lf-textarea lf-alert-input" data-alert-input placeholder="${esc(options.placeholder || "")}"></textarea>`
    : `<input class="lf-input lf-alert-input" data-alert-input type="${esc(options.inputType || "text")}" placeholder="${esc(options.placeholder || "")}">`;
  const overlay = document.createElement("div");
  overlay.className = "lf-alert-backdrop";
  overlay.innerHTML = `<div class="lf-alert lf-alert--info" role="dialog" aria-modal="true" aria-labelledby="lf-alert-title" aria-describedby="lf-alert-body">
    <div class="lf-alert-icon">${icon("edit", 22)}</div>
    <div class="lf-alert-main">
      <h2 id="lf-alert-title">${esc(options.title || "Input needed")}</h2>
      <div class="lf-alert-body" id="lf-alert-body">${esc(String(message || ""))}</div>
      ${field}
      <div class="lf-alert-error" data-alert-error hidden></div>
      <div class="lf-alert-actions">
        <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-alert-cancel>${esc(options.cancelLabel || "Cancel")}</button>
        <button type="button" class="lf-btn lf-btn--primary lf-btn--sm" data-alert-ok>${esc(options.okLabel || "Save")}</button>
      </div>
    </div>
  </div>`;
  document.body.append(overlay);

  const input = overlay.querySelector("[data-alert-input]");
  const error = overlay.querySelector("[data-alert-error]");
  const ok = overlay.querySelector("[data-alert-ok]");
  const cancel = overlay.querySelector("[data-alert-cancel]");
  input.value = options.value == null ? "" : String(options.value);
  if (options.multiline) input.rows = Number(options.rows) || 3;

  const submit = () => {
    const value = input.value;
    if (options.required && !String(value).trim()) {
      error.hidden = false;
      error.textContent = options.requiredMessage || "Enter a value before continuing.";
      input.focus();
      return;
    }
    closeActive(String(value));
  };
  const onKey = (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      closeActive(null);
    } else if (event.key === "Enter" && (!options.multiline || event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      submit();
    }
  };
  document.addEventListener("keydown", onKey);
  overlay.addEventListener("click", (event) => {
    if (event.target === overlay) closeActive(null);
  });
  ok?.addEventListener("click", submit);
  cancel?.addEventListener("click", () => closeActive(null));
  window.setTimeout(() => {
    input?.focus();
    if (!options.multiline) input?.select();
  }, 20);

  item.overlay = overlay;
  item.onKey = onKey;
}

/** Optional aliases for future UI code. */
export function alertSuccess(message, options = {}) {
  return showAlert(message, { ...options, kind: "success" });
}

export function alertError(message, options = {}) {
  return showAlert(message, { ...options, kind: "danger" });
}

export function alertWarning(message, options = {}) {
  return showAlert(message, { ...options, kind: "warning" });
}
