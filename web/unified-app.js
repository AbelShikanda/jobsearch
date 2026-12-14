/* LeadForge 2.1 unified dashboard shell and router. */
import { api, ApiError, getWorkspaceId, setWorkspaceId } from "./lib/api.js";
import { clear, el, esc, icon, qs, qsa, toast } from "./lib/dom.js";
import { showAlert, showConfirm } from "./lib/alert.js";
import { relativeTime, titleCase } from "./lib/format.js";
import { applyTheme, getTheme, initThemeToggle, THEMES } from "./lib/theme.js";
import {
  dismissInstallPrompt, getPwaState, getUpdateNoticeKey, initPwa, isMobile,
  promptInstall,
} from "./lib/pwa.js";

import { renderOverview } from "./views/app/overview.js";
import { renderAccounts, renderAccountDetail } from "./views/app/accounts.js";
import { renderDiscover } from "./views/app/discover.js";
import { renderCampaigns } from "./views/app/campaigns.js";
import { renderPipeline } from "./views/app/pipeline.js";
import { renderContacts } from "./views/app/contacts.js";
import { renderProducts } from "./views/app/products.js";
import { renderSkills } from "./views/app/skills.js";
import { renderKnowledge } from "./views/app/knowledge.js";
import { renderIcps } from "./views/app/icps.js";
import { renderWorkspaces } from "./views/app/workspaces.js";
import { renderIntelligence } from "./views/app/intelligence.js";
import { renderSources } from "./views/app/sources.js";
import { renderReview } from "./views/app/review.js";
import { renderScoring } from "./views/app/scoring.js";
import { renderReports } from "./views/app/reports.js";
import { renderSettings } from "./views/app/settings.js";
import { renderHelp } from "./views/app/help.js";

export const NAV_GROUPS = [
  {
    label: "Overview",
    items: [{ href: "/overview", label: "Overview", icon: "spark" }],
  },
  {
    label: "Acquisition",
    items: [
      { href: "/campaigns", label: "Campaigns", icon: "send" },
      { href: "/discover", label: "Discover Businesses", icon: "search" },
      { href: "/accounts", label: "Accounts & Results", icon: "database" },
      { href: "/pipeline", label: "Sales Pipeline", icon: "target" },
      { href: "/contacts", label: "Contacts", icon: "check" },
    ],
  },
  {
    label: "My Business",
    items: [
      { href: "/products", label: "Products & Services", icon: "box" },
      { href: "/skills", label: "Skills", icon: "spark" },
      { href: "/knowledge", label: "Knowledge Base", icon: "lock" },
      { href: "/icps", label: "Ideal Customer Profiles", icon: "target" },
      { href: "/workspaces", label: "Workspaces", icon: "settings" },
    ],
  },
  {
    label: "Intelligence",
    items: [
      { href: "/intelligence", label: "AI Intelligence", icon: "spark" },
      { href: "/sources", label: "Research Sources", icon: "external" },
      { href: "/review", label: "Review & Processing", icon: "check" },
      { href: "/scoring", label: "Scoring & Insights", icon: "up" },
    ],
  },
  {
    label: "Management",
    items: [
      { href: "/reports", label: "Reports & Analytics", icon: "up" },
      { href: "/settings", label: "Settings", icon: "settings" },
      { href: "/help", label: "Help & Support", icon: "info" },
    ],
  },
];

const ROUTES = [
  { path: "/overview", title: "Overview", render: renderOverview },
  { path: "/dashboard", title: "Overview", render: renderOverview },
  { path: "/", title: "Overview", render: renderOverview },
  { path: "/app", title: "Overview", render: renderOverview },
  { path: "/discover", title: "Discover Businesses", render: renderDiscover },
  { path: "/campaigns", title: "Campaigns", render: renderCampaigns },
  { path: "/accounts", title: "Accounts & Results", render: renderAccounts },
  { path: "/pipeline", title: "Sales Pipeline", render: renderPipeline },
  { path: "/contacts", title: "Contacts", render: renderContacts },
  { path: "/products", title: "Products & Services", render: renderProducts },
  { path: "/skills", title: "Skills", render: renderSkills },
  { path: "/knowledge", title: "Knowledge Base", render: renderKnowledge },
  { path: "/icps", title: "Ideal Customer Profiles", render: renderIcps },
  { path: "/workspaces", title: "Workspaces", render: renderWorkspaces },
  { path: "/intelligence", title: "AI Intelligence", render: renderIntelligence },
  { path: "/sources", title: "Research Sources", render: renderSources },
  { path: "/review", title: "Review & Processing", render: renderReview },
  { path: "/scoring", title: "Scoring & Insights", render: renderScoring },
  { path: "/reports", title: "Reports & Analytics", render: renderReports },
  { path: "/settings", title: "Settings", render: renderSettings },
  { path: "/help", title: "Help & Support", render: renderHelp },
  { path: "/setup", title: "Workspaces", render: renderWorkspaces },
];

const WORKSPACE_COLORS = {
  amber: "var(--accent)",
  blue: "var(--secondary)",
  green: "var(--success)",
  rose: "var(--danger)",
  violet: "var(--info)",
  slate: "var(--muted)",
};

const state = {
  workspaces: [],
  workspace: null,
  settings: null,
  meta: null,
  notifications: [],
  unread: 0,
  search: { timer: null, controller: null, index: -1, results: null },
  menus: [],
  lastRoute: null,
};

function workspaceColor(workspace) {
  return WORKSPACE_COLORS[workspace?.color] || "var(--accent)";
}

function initials(value) {
  return String(value || "LF")
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() || "")
    .join("") || "LF";
}

function currentPath() {
  return window.location.pathname.replace(/\/+$/, "") || "/";
}

function navHrefFor(path) {
  if (path === "/" || path === "/dashboard" || path === "/app") return "/overview";
  if (path.startsWith("/accounts/")) return "/accounts";
  return path;
}

function renderNav() {
  const nav = qs("#lf-nav");
  if (!nav) return;
  const active = navHrefFor(currentPath());
  nav.innerHTML = NAV_GROUPS.map((group) => `
    <div class="lf-nav-group">
      <div class="lf-nav-label">${esc(group.label)}</div>
      ${group.items.map((item) => `
        <a class="lf-nav-item" href="${esc(item.href)}"
          ${active === item.href ? 'aria-current="page"' : ""}>
          ${icon(item.icon, 17)}
          <span>${esc(item.label)}</span>
        </a>`).join("")}
    </div>`).join("");
  const activeItem = nav.querySelector('[aria-current="page"]');
  if (activeItem) {
    const navRect = nav.getBoundingClientRect();
    const itemRect = activeItem.getBoundingClientRect();
    if (itemRect.bottom > navRect.bottom) {
      nav.scrollTop += itemRect.bottom - navRect.bottom + 6;
    } else if (itemRect.top < navRect.top) {
      nav.scrollTop -= navRect.top - itemRect.top + 6;
    }
  }
}

function updateWorkspaceChrome() {
  const workspace = state.workspace || {};
  const color = workspaceColor(workspace);
  const avatar = initials(workspace.name);
  for (const id of ["#lf-workspace-avatar", "#lf-workspace-switch-avatar"]) {
    const node = qs(id);
    if (node) {
      node.textContent = avatar;
      node.style.color = color;
      node.style.borderColor = `color-mix(in srgb, ${color} 50%, transparent)`;
      node.style.background = `color-mix(in srgb, ${color} 14%, var(--surface-2))`;
    }
  }
  const name = qs("#lf-workspace-name");
  if (name) name.textContent = workspace.name || "Default Workspace";
  const switchName = qs("#lf-workspace-switch-name");
  if (switchName) switchName.textContent = workspace.name || "Default Workspace";
  const description = qs("#lf-workspace-description");
  if (description) {
    description.textContent = workspace.description || "No description yet — add one in Workspaces.";
  }
  const userName = qs("#lf-user-name");
  if (userName) userName.textContent = workspace.owner_name || "Local operator";
  const role = qs("#lf-user-role");
  if (role) role.textContent = workspace.owner_email || "Owner";
  const profileAvatar = qs("#lf-profile-avatar");
  if (profileAvatar) profileAvatar.textContent = initials(workspace.owner_name || "LF");
  const userAvatar = qs("#lf-user-avatar");
  if (userAvatar) userAvatar.textContent = initials(workspace.owner_name || "LF");
  const dot = qs("#lf-unread-dot");
  if (dot) dot.hidden = !state.unread;
  const versionLabel = qs("#lf-version-label");
  if (versionLabel) {
    versionLabel.textContent = state.meta?.version
      ? `LeadForge v${state.meta.version} · Local-only`
      : "LeadForge · Local-only";
  }
  for (const node of qsa("[data-theme-choice]")) {
    node.classList.toggle("is-active", node.dataset.themeChoice === getTheme());
  }
  document.body.dataset.workspaceColor = workspace.color || "amber";
}

function closeMenus() {
  qsa(".lf-menu, .lf-menu-backdrop").forEach((node) => node.remove());
  state.menus = [];
}

function openMenu(anchor, html, { onMount, className = "" } = {}) {
  closeMenus();
  const node = el("div", {
    class: `lf-menu ${className}`.trim(),
    role: "menu",
  });
  node.innerHTML = html;
  document.body.append(node);
  const rect = anchor.getBoundingClientRect();
  const width = Math.min(360, window.innerWidth - 24);
  node.style.width = `${width}px`;
  const left = Math.min(
    Math.max(12, rect.left + rect.width - width),
    window.innerWidth - width - 12,
  );
  node.style.left = `${left}px`;
  const top = rect.bottom + 8;
  node.style.top = `${Math.min(top, window.innerHeight - 120)}px`;
  node.addEventListener("click", (event) => event.stopPropagation());
  onMount?.(node);
  state.menus.push(node);
  window.setTimeout(() => {
    const close = (event) => {
      if (node.contains(event.target)) return;
      closeMenus();
      document.removeEventListener("click", close);
      document.removeEventListener("keydown", onKey);
    };
    const onKey = (event) => {
      if (event.key === "Escape") {
        closeMenus();
        document.removeEventListener("click", close);
        document.removeEventListener("keydown", onKey);
      }
    };
    document.addEventListener("click", close);
    document.addEventListener("keydown", onKey);
  }, 0);
  return node;
}

function workspaceMenu(anchor) {
  openMenu(anchor, `
    <div class="lf-menu-head">
      <span>Switch workspace</span>
      <a class="lf-menu-link" href="/workspaces?new=1">+ Create</a>
    </div>
    <div class="lf-menu-list">
      ${state.workspaces.map((workspace) => `
        <button type="button" class="lf-menu-item lf-menu-workspace ${workspace.id === state.workspace?.id ? "is-active" : ""}"
          data-workspace="${esc(workspace.id)}" ${workspace.archived ? "disabled" : ""}>
          <span class="lf-menu-avatar" style="color:${workspaceColor(workspace)};border-color:color-mix(in srgb, ${workspaceColor(workspace)} 50%, transparent)">${esc(initials(workspace.name))}</span>
          <span class="lf-menu-item-text">
            <strong>${esc(workspace.name)}</strong>
            <span>${esc(workspace.archived ? "Archived workspace" : (workspace.description || "No description"))}</span>
          </span>
          ${workspace.id === state.workspace?.id ? '<span class="lf-menu-check">' + icon("check", 14) + "</span>" : ""}
        </button>`).join("")}
    </div>
    <div class="lf-menu-foot"><a href="/workspaces">Manage workspaces</a></div>
  `, {
    onMount(node) {
      node.addEventListener("click", async (event) => {
        const button = event.target.closest("[data-workspace]");
        if (!button) return;
        closeMenus();
        if (button.dataset.workspace === state.workspace?.id) return;
        await switchWorkspace(button.dataset.workspace);
      });
    },
  });
}

async function switchWorkspace(workspaceId) {
  try {
    const payload = await api("/api/workspaces/switch", {
      method: "POST",
      body: { workspace_id: workspaceId },
      workspaceId: "",
    });
    setWorkspaceId(payload.workspace.id);
    state.workspace = payload.workspace;
    state.workspaces = state.workspaces.map((item) =>
      item.id === payload.workspace.id ? payload.workspace : item);
    updateWorkspaceChrome();
    await loadNotifications();
    await renderRoute();
    toast(`Switched to ${payload.workspace.name}. All data is now isolated to this workspace.`, "success");
  } catch (error) {
    toast(error.message || "Could not switch workspace.", "danger");
  }
}

async function notificationMenu(anchor) {
  let payload;
  try {
    payload = await api("/api/notifications?limit=20");
  } catch (error) {
    toast(error.message || "Could not load notifications.", "danger");
    return;
  }
  state.notifications = payload.notifications || [];
  state.unread = payload.unread || 0;
  updateWorkspaceChrome();
  const items = state.notifications.length ? state.notifications.map((item) => `
    <button type="button" class="lf-notification-item ${item.read_at ? "" : "is-unread"}"
      data-notification="${esc(item.id)}" data-link="${esc(item.link || "")}">
      <span class="lf-notification-dot"></span>
      <span class="lf-notification-text">
        <strong>${esc(item.title || "Notification")}</strong>
        <span>${esc(item.body || "")}</span>
        <em>${esc(relativeTime(item.created_at))}</em>
      </span>
    </button>`).join("") : `<div class="lf-menu-empty">No notifications yet. Campaign completion, research failures, and qualified opportunities appear here.</div>`;
  const node = openMenu(anchor, `
    <div class="lf-menu-head">
      <span>Notifications${state.unread ? ` <span class="lf-badge lf-badge--accent">${state.unread}</span>` : ""}</span>
      <button type="button" class="lf-menu-link" data-read-all>Mark all read</button>
    </div>
    <div class="lf-menu-list lf-notification-list">${items}</div>
  `, {
    onMount(menu) {
      menu.querySelector("[data-read-all]")?.addEventListener("click", async () => {
        await api("/api/notifications/read-all", { method: "POST", body: {} });
        await loadNotifications();
        menu.remove();
      });
      menu.addEventListener("click", async (event) => {
        const button = event.target.closest("[data-notification]");
        if (!button) return;
        await api(`/api/notifications/${encodeURIComponent(button.dataset.notification)}/read`, {
          method: "POST", body: {},
        }).catch(() => null);
        const link = button.dataset.link;
        closeMenus();
        await loadNotifications();
        if (link) navigate(link);
      });
    },
  });
  return node;
}

function profileMenu(anchor) {
  const workspace = state.workspace || {};
  openMenu(anchor, `
    <div class="lf-profile-menu-head">
      <span class="lf-user-avatar">${esc(initials(workspace.owner_name || "LF"))}</span>
      <span><strong>${esc(workspace.owner_name || "Local operator")}</strong><small>${esc(workspace.owner_email || "Local owner")}</small></span>
    </div>
    <div class="lf-menu-list">
      <a class="lf-menu-item" href="/settings">${icon("settings", 15)} Settings</a>
      <a class="lf-menu-item" href="/workspaces">${icon("box", 15)} Workspaces</a>
      <a class="lf-menu-item" href="/help">${icon("info", 15)} Help & Support</a>
      <div class="lf-menu-divider"></div>
      ${THEMES.map((theme) => `
        <button type="button" class="lf-menu-item" data-theme-menu="${theme.id}">
          ${icon(theme.icon, 15)} ${esc(theme.label)} theme
          ${getTheme() === theme.id ? '<span class="lf-menu-check">' + icon("check", 13) + "</span>" : ""}
        </button>`).join("")}
    </div>
  `, {
    onMount(node) {
      node.addEventListener("click", (event) => {
        const theme = event.target.closest("[data-theme-menu]");
        if (!theme) return;
        applyTheme(theme.dataset.themeMenu);
        updateWorkspaceChrome();
        closeMenus();
      });
    },
  });
}

async function loadNotifications() {
  try {
    const payload = await api("/api/notifications?limit=10");
    state.notifications = payload.notifications || [];
    state.unread = payload.unread || 0;
    const dot = qs("#lf-unread-dot");
    if (dot) dot.hidden = !state.unread;
  } catch (error) {
    /* Notifications must never block the application shell. */
  }
}

function renderSearchResults(payload) {
  const node = qs("#lf-search-results");
  if (!node) return;
  if (!payload || !payload.groups?.length) {
    node.hidden = false;
    node.innerHTML = `<div class="lf-search-empty">
      <strong>No results for “${esc(payload?.query || "")}”</strong>
      <span>Try a business name, domain, contact, campaign, product, skill, or document.</span>
    </div>`;
    return;
  }
  let index = 0;
  node.hidden = false;
  node.innerHTML = payload.groups.map((group) => `
    <div class="lf-search-group">
      <div class="lf-search-group-label">${esc(group.label)}</div>
      ${group.items.map((item) => {
        const current = index++;
        return `<a class="lf-search-result" href="${esc(item.href)}" data-result-index="${current}">
          <span class="lf-search-result-main">
            <strong>${esc(item.title)}</strong>
            <span>${esc(item.subtitle || "")}</span>
          </span>
          <em>${esc(item.meta || "")}</em>
        </a>`;
      }).join("")}
    </div>`).join("");
  state.search.results = payload;
  state.search.index = -1;
}

async function runSearch(query, { focus = false } = {}) {
  const node = qs("#lf-search-results");
  if (!node) return;
  if (query.trim().length < 2) {
    node.hidden = true;
    node.innerHTML = "";
    return;
  }
  try {
    const payload = await api(`/api/search?q=${encodeURIComponent(query.trim())}`);
    renderSearchResults(payload);
    if (focus) {
      node.querySelector(".lf-search-result")?.focus();
    }
  } catch (error) {
    node.hidden = false;
    node.innerHTML = `<div class="lf-search-empty"><strong>Search failed</strong><span>${esc(error.message)}</span></div>`;
  }
}

function bindSearch() {
  const form = qs("#lf-search-form");
  const input = qs("#lf-global-search");
  const results = qs("#lf-search-results");
  if (!form || !input || !results) return;
  input.addEventListener("input", () => {
    window.clearTimeout(state.search.timer);
    state.search.timer = window.setTimeout(() => runSearch(input.value), 220);
  });
  input.addEventListener("focus", () => {
    if (input.value.trim().length >= 2) runSearch(input.value);
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const first = results.querySelector(".lf-search-result");
    if (first) {
      navigate(first.getAttribute("href"));
      closeSearch();
    } else if (input.value.trim()) {
      navigate(`/accounts?q=${encodeURIComponent(input.value.trim())}`);
      closeSearch();
    }
  });
  input.addEventListener("keydown", (event) => {
    const items = Array.from(results.querySelectorAll(".lf-search-result"));
    if (!items.length) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      state.search.index = Math.min(state.search.index + 1, items.length - 1);
      items[state.search.index]?.focus();
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      state.search.index = Math.max(state.search.index - 1, 0);
      items[state.search.index]?.focus();
    } else if (event.key === "Escape") {
      closeSearch();
    }
  });
  results.addEventListener("click", (event) => {
    const link = event.target.closest(".lf-search-result");
    if (!link) return;
    event.preventDefault();
    event.stopPropagation();
    navigate(link.getAttribute("href"));
    closeSearch();
  });
  document.addEventListener("click", (event) => {
    if (!form.contains(event.target)) results.hidden = true;
  });
  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      input.focus();
      input.select();
    }
  });
}

function closeSearch() {
  const results = qs("#lf-search-results");
  const input = qs("#lf-global-search");
  if (results) {
    results.hidden = true;
    results.innerHTML = "";
  }
  if (input) input.value = "";
  state.search.index = -1;
}

export function navigate(path, { replace = false } = {}) {
  if (!path) return;
  const target = new URL(path, window.location.origin);
  if (target.origin !== window.location.origin) {
    window.location.href = path;
    return;
  }
  if (replace) window.history.replaceState({}, "", target.pathname + target.search + target.hash);
  else window.history.pushState({}, "", target.pathname + target.search + target.hash);
  closeMenus();
  renderRoute();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function matchRoute(path) {
  if (path.startsWith("/accounts/")) {
    const id = decodeURIComponent(path.slice("/accounts/".length).split("/")[0]);
    return { route: { title: "Account", render: renderAccountDetail }, params: { id } };
  }
  const route = ROUTES.find((item) => item.path === path);
  return route ? { route, params: {} } : null;
}

async function renderRoute() {
  const root = qs("#leads-root");
  if (!root) return;
  const path = currentPath();
  const matched = matchRoute(path);
  if (!matched) {
    root.innerHTML = `
      <section class="lf-empty lf-empty--page">
        <div class="lf-empty-icon">${icon("search", 24)}</div>
        <h2>Page not found</h2>
        <p>The requested LeadForge page does not exist.</p>
        <a class="lf-btn lf-btn--primary" href="/overview">Back to Overview</a>
      </section>`;
    renderNav();
    return;
  }
  state.lastRoute = path;
  renderNav();
  document.title = `${matched.route.title} · LeadForge`;
  const ctx = {
    state,
    api,
    navigate,
    root,
    workspace: state.workspace,
    workspaces: state.workspaces,
    settings: state.settings,
    meta: state.meta,
    refreshShell: async () => {
      await loadWorkspaceData();
      await loadNotifications();
      updateWorkspaceChrome();
    },
    switchWorkspace,
    renderRoute,
    openMenu,
    workspaceColor,
    initials,
  };
  try {
    await matched.route.render(root, ctx, matched.params);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404 && error.code === "WORKSPACE_NOT_FOUND") {
      setWorkspaceId("");
      const payload = await api("/api/workspaces", { workspaceId: "" }).catch(() => null);
      if (payload?.workspaces?.length) {
        state.workspaces = payload.workspaces;
        state.workspace = payload.workspaces.find((item) => item.id === payload.current_workspace_id)
          || payload.workspaces[0];
        setWorkspaceId(state.workspace.id);
        updateWorkspaceChrome();
        return renderRoute();
      }
    }
    root.innerHTML = `
      <section class="lf-error-box" role="alert">
        <div class="lf-error-title">${esc(matched.route.title)} could not load</div>
        <p>${esc(error.message || "The local server did not respond.")}</p>
        <div class="lf-actions">
          <button type="button" class="lf-btn lf-btn--primary" data-retry>Retry</button>
          <a class="lf-btn" href="/overview">Overview</a>
        </div>
      </section>`;
    root.querySelector("[data-retry]")?.addEventListener("click", renderRoute, { once: true });
  }
}

async function loadWorkspaceData() {
  const payload = await api("/api/workspaces", { workspaceId: "" });
  state.workspaces = payload.workspaces || [];
  if (!state.workspaces.length) {
    state.workspace = null;
    return;
  }
  const stored = getWorkspaceId();
  const configuredDefault = state.settings?.default_workspace_id || "";
  const active = state.workspaces.find((item) => item.id === stored && !item.archived)
    || state.workspaces.find((item) => item.id === configuredDefault && !item.archived)
    || state.workspaces.find((item) => item.id === payload.current_workspace_id && !item.archived)
    || state.workspaces.find((item) => item.is_default && !item.archived)
    || state.workspaces.find((item) => !item.archived)
    || state.workspaces[0];
  state.workspace = active;
  if (active) setWorkspaceId(active.id);
}

let installPromptShown = false;

function syncPwaChrome(snapshot = getPwaState()) {
  const button = qs("#lf-install-app");
  if (!button) return;
  const show = Boolean(snapshot.canInstall) && !snapshot.installed && !snapshot.standalone;
  button.hidden = !show;
  button.title = show ? "Install LeadForge as a desktop or mobile app" : "";
}

async function maybePromptInstall() {
  if (installPromptShown) return;
  const snapshot = getPwaState();
  if (!snapshot.shouldPromptInstall) return;
  if (snapshot.canInstall) {
    installPromptShown = true;
    const mobile = isMobile();
    const accepted = await showConfirm(
      mobile
        ? "Add LeadForge to your Home Screen for a full-screen app experience with the LeadForge icon?"
        : "Add LeadForge to your desktop and taskbar? This installs the app with the LeadForge icon, opens it in its own window, and keeps your local data in place.",
      {
        title: "Install LeadForge",
        okLabel: "Install app",
        cancelLabel: "Not now",
        kind: "info",
      },
    );
    if (!accepted) {
      dismissInstallPrompt();
      syncPwaChrome();
      return;
    }
    await promptInstall();
    syncPwaChrome();
    return;
  }
  if (snapshot.isIos && !snapshot.standalone && !snapshot.installed) {
    installPromptShown = true;
    await showAlert(
      "To add LeadForge to your Home Screen, open the Share menu in Safari and choose Add to Home Screen.",
      { title: "Install LeadForge", okLabel: "Got it", kind: "info" },
    );
    dismissInstallPrompt();
  }
}

function notifyUpdateAvailable(snapshot = getPwaState()) {
  if (!snapshot.updateAvailable) return;
  const version = snapshot.pendingVersion || snapshot.serverVersion || "available";
  const key = getUpdateNoticeKey();
  try {
    if (window.localStorage.getItem(key) === version) return;
    window.localStorage.setItem(key, version);
  } catch (error) {
    /* The one-time toast is optional. */
  }
  toast(
    `LeadForge ${version} is ready. Open Settings → App & Updates to apply it when you choose.`,
    "info",
  );
}

function setupPwaUi() {
  syncPwaChrome();
  qs("#lf-install-app")?.addEventListener("click", async () => {
    const snapshot = getPwaState();
    if (!snapshot.canInstall) {
      navigate("/settings?section=app");
      return;
    }
    await promptInstall();
    syncPwaChrome();
  });
  window.addEventListener("lf:pwa", (event) => syncPwaChrome(event.detail));
  window.addEventListener("lf:pwa-install-available", () => {
    syncPwaChrome();
    window.setTimeout(() => { maybePromptInstall().catch(() => null); }, 900);
  });
  window.addEventListener("lf:pwa-installed", () => {
    syncPwaChrome();
    toast("LeadForge installed. You can now open it as a desktop or mobile app.", "success");
  });
  window.addEventListener("lf:pwa-update-available", (event) => {
    notifyUpdateAvailable(event.detail);
  });
  initPwa()
    .then((snapshot) => {
      syncPwaChrome(snapshot);
      notifyUpdateAvailable(snapshot);
      window.setTimeout(() => { maybePromptInstall().catch(() => null); }, 1100);
    })
    .catch(() => null);
}

function bindShell() {
  initThemeToggle(qs("#theme-toggle"));
  qsa("[data-theme-choice]").forEach((button) => {
    button.addEventListener("click", () => {
      applyTheme(button.dataset.themeChoice);
      updateWorkspaceChrome();
    });
  });
  qs("#lf-workspace-switch")?.addEventListener("click", (event) => {
    workspaceMenu(event.currentTarget);
  });
  qs("#lf-workspace-indicator")?.addEventListener("click", (event) => {
    workspaceMenu(event.currentTarget);
  });
  qs("#lf-notifications")?.addEventListener("click", (event) => {
    notificationMenu(event.currentTarget);
  });
  qs("#lf-profile")?.addEventListener("click", (event) => {
    profileMenu(event.currentTarget);
  });
  qs("#lf-mobile-nav")?.addEventListener("click", () => {
    qs("#lf-sidebar")?.classList.toggle("is-open");
  });
  bindSearch();

  document.addEventListener("click", (event) => {
    if (event.defaultPrevented) return;
    const anchor = event.target.closest("a");
    if (!anchor) return;
    if (anchor.target === "_blank" || anchor.hasAttribute("download")) return;
    if (anchor.dataset.external === "true") return;
    const href = anchor.getAttribute("href") || "";
    if (!href || href.startsWith("#") || href.startsWith("mailto:") || href.startsWith("tel:")) return;
    if (href === "/legacy" || href === "/index.html") return;
    const url = new URL(anchor.href, window.location.origin);
    if (url.origin !== window.location.origin) return;
    event.preventDefault();
    navigate(url.pathname + url.search + url.hash);
  });

  window.addEventListener("popstate", renderRoute);
  document.addEventListener("lf:theme", () => updateWorkspaceChrome());
}

async function boot() {
  bindShell();
  setupPwaUi();
  try {
    const settingsPayload = await api("/api/settings/global", { workspaceId: "" });
    state.settings = settingsPayload.settings || {};
    state.meta = settingsPayload.meta || {};
    try {
      window.localStorage.setItem("lf-date-format", state.settings.date_format || "iso");
    } catch (error) {
      /* Formatting preference is optional. */
    }
    await loadWorkspaceData();
    await loadNotifications();
    updateWorkspaceChrome();
    if (!getWorkspaceId() || !state.workspace) {
      qs("#leads-root").innerHTML = `
        <section class="lf-empty lf-empty--page">
          <div class="lf-empty-icon">${icon("box", 24)}</div>
          <h2>Your business activities deserve separate workspaces.</h2>
          <p>Create your first workspace to start discovering businesses, building knowledge, and running campaigns.</p>
          <a class="lf-btn lf-btn--primary" href="/workspaces?new=1">Create Workspace</a>
        </section>`;
      return;
    }
    renderNav();
    await renderRoute();
  } catch (error) {
    const root = qs("#leads-root");
    if (root) {
      root.innerHTML = `
        <section class="lf-error-box" role="alert">
          <div class="lf-error-title">LeadForge could not start</div>
          <p>${esc(error.message || "The local server did not respond.")}</p>
          <button type="button" class="lf-btn lf-btn--primary" data-boot-retry>Retry</button>
        </section>`;
      root.querySelector("[data-boot-retry]")?.addEventListener("click", boot, { once: true });
    }
  }
}

document.addEventListener("DOMContentLoaded", boot);
