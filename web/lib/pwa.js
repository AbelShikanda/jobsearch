/* PWA install and user-controlled update state for LeadForge. */

const VERSION_KEY = "lf-app-version";
const INSTALL_DISMISS_KEY = "lf-pwa-install-dismissed";
const UPDATE_NOTICE_KEY = "lf-pwa-update-notified";
const INSTALL_DISMISS_DAYS = 7;

const state = {
  initialized: false,
  initPromise: null,
  deferredPrompt: null,
  standalone: false,
  installed: false,
  registration: null,
  waitingWorker: null,
  waitingVersion: "",
  serverVersion: "",
  appliedVersion: "",
  pendingVersion: "",
  updateAvailable: false,
  updateSource: "",
  checking: false,
  updating: false,
  checkedAt: "",
  error: "",
  lastUpdateNotice: "",
};

export function isStandalone() {
  if (typeof window === "undefined") return false;
  try {
    return Boolean(
      window.matchMedia("(display-mode: standalone)").matches
      || window.matchMedia("(display-mode: minimal-ui)").matches
      || window.navigator.standalone === true,
    );
  } catch (error) {
    return false;
  }
}

export function isMobile() {
  if (typeof navigator === "undefined") return false;
  const ua = navigator.userAgent || "";
  return /Android|iPhone|iPad|iPod|Mobile/i.test(ua)
    || (window.matchMedia && window.matchMedia("(pointer: coarse)").matches);
}

export function isIos() {
  if (typeof navigator === "undefined") return false;
  const ua = navigator.userAgent || "";
  return /iPhone|iPad|iPod/i.test(ua)
    || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
}

export function getPlatform() {
  if (typeof navigator === "undefined") return "other";
  if (isIos()) return "ios";
  const ua = navigator.userAgent || "";
  if (/Android/i.test(ua)) return "android";
  if (/Windows/i.test(ua)) return "windows";
  if (/Mac/i.test(ua)) return "mac";
  if (/Linux/i.test(ua)) return "linux";
  return "other";
}

export function getManualInstallSteps() {
  const platform = getPlatform();
  if (platform === "ios") {
    return [
      "Open LeadForge in Safari.",
      "Tap the Share button.",
      "Choose Add to Home Screen, then tap Add.",
    ];
  }
  if (platform === "android") {
    return [
      "Open LeadForge in Chrome, Edge, or Samsung Internet.",
      "Open the browser menu (three dots).",
      "Choose Install app or Add to Home screen, then confirm.",
    ];
  }
  if (platform === "mac") {
    return [
      "Open LeadForge in Chrome, Edge, or Safari.",
      "In Chrome or Edge, use the install icon in the address bar, or the browser menu → Install page as app / Apps → Install this site as an app.",
      "In Safari, choose File → Add to Dock.",
    ];
  }
  return [
    "Open LeadForge in Chrome or Edge.",
    "Use the install icon in the address bar, or open the browser menu.",
    "Choose Install page as app (Edge: Apps → Install this site as an app).",
    "Confirm the install. The LeadForge shortcut appears on your desktop, Start menu, or taskbar.",
  ];
}

function readStoredVersion() {
  try {
    return window.localStorage.getItem(VERSION_KEY) || "";
  } catch (error) {
    return "";
  }
}

function writeStoredVersion(version) {
  if (!version) return;
  try {
    window.localStorage.setItem(VERSION_KEY, version);
  } catch (error) {
    /* Version storage is optional. */
  }
}

function installDismissedAt() {
  try {
    const raw = window.localStorage.getItem(INSTALL_DISMISS_KEY);
    const parsed = raw ? Date.parse(raw) : 0;
    return Number.isFinite(parsed) ? parsed : 0;
  } catch (error) {
    return 0;
  }
}

export function dismissInstallPrompt() {
  try {
    window.localStorage.setItem(INSTALL_DISMISS_KEY, new Date().toISOString());
  } catch (error) {
    /* Dismissal persistence is optional. */
  }
  emit();
}

export function clearInstallDismissal() {
  try {
    window.localStorage.removeItem(INSTALL_DISMISS_KEY);
  } catch (error) {
    /* Dismissal persistence is optional. */
  }
}

export function shouldPromptInstall() {
  if (isStandalone() || state.installed) return false;
  const dismissed = installDismissedAt();
  if (!dismissed) return true;
  return (Date.now() - dismissed) > INSTALL_DISMISS_DAYS * 24 * 60 * 60 * 1000;
}

export function getPwaState() {
  return {
    standalone: state.standalone,
    installed: state.installed,
    canInstall: Boolean(state.deferredPrompt) && !state.standalone && !state.installed,
    serverVersion: state.serverVersion,
    appliedVersion: state.appliedVersion,
    pendingVersion: state.pendingVersion,
    updateAvailable: state.updateAvailable,
    updateSource: state.updateSource,
    checking: state.checking,
    updating: state.updating,
    checkedAt: state.checkedAt,
    error: state.error,
    platform: getPlatform(),
    isIos: isIos(),
    isMobile: isMobile(),
    shouldPromptInstall: shouldPromptInstall(),
    manualSteps: getManualInstallSteps(),
  };
}

function emit() {
  window.dispatchEvent(new CustomEvent("lf:pwa", { detail: getPwaState() }));
}

function queryWorkerVersion(worker) {
  return new Promise((resolve) => {
    if (!worker) {
      resolve("");
      return;
    }
    const channel = new MessageChannel();
    const timer = window.setTimeout(() => resolve(""), 700);
    channel.port1.onmessage = (event) => {
      window.clearTimeout(timer);
      resolve(String(event.data?.version || ""));
    };
    try {
      worker.postMessage({ type: "GET_VERSION" }, [channel.port2]);
    } catch (error) {
      window.clearTimeout(timer);
      resolve("");
    }
  });
}

async function markWaiting(worker) {
  if (!worker) return;
  const fresh = state.waitingWorker !== worker;
  state.waitingWorker = worker;
  state.updateAvailable = true;
  state.updateSource = state.serverVersion && state.appliedVersion !== state.serverVersion ? "both" : "sw";
  if (state.serverVersion && !state.pendingVersion) {
    state.pendingVersion = state.serverVersion;
  }
  if (fresh) {
    const version = await queryWorkerVersion(worker);
    if (version) {
      state.waitingVersion = version;
      state.pendingVersion = version;
    }
    emit();
    const noticeKey = `${state.pendingVersion || "pending"}`;
    if (state.lastUpdateNotice !== noticeKey) {
      state.lastUpdateNotice = noticeKey;
      window.dispatchEvent(new CustomEvent("lf:pwa-update-available", {
        detail: getPwaState(),
      }));
    }
  }
}

export async function checkForUpdates({ updateRegistration = true } = {}) {
  state.checking = true;
  emit();
  try {
    const response = await fetch("/api/server/info", { cache: "no-store" });
    if (!response.ok) throw new Error(`Update check failed (${response.status}).`);
    const payload = await response.json();
    const serverVersion = String(payload.version || payload.server?.version || "");
    state.serverVersion = serverVersion;

    let applied = readStoredVersion();
    if (!applied && serverVersion) {
      applied = serverVersion;
      writeStoredVersion(applied);
    }
    state.appliedVersion = applied;

    if (state.registration && updateRegistration) {
      try {
        await state.registration.update();
      } catch (error) {
        /* Registration update failures are reported by the next check. */
      }
    }
    const waiting = state.registration?.waiting || null;
    if (waiting) {
      await markWaiting(waiting);
    } else {
      state.waitingWorker = null;
      state.waitingVersion = "";
    }

    const serverUpdate = Boolean(
      state.serverVersion && state.appliedVersion && state.appliedVersion !== state.serverVersion,
    );
    state.updateAvailable = Boolean(state.waitingWorker || serverUpdate);
    state.updateSource = state.waitingWorker && serverUpdate
      ? "both"
      : state.waitingWorker
        ? "sw"
        : serverUpdate
          ? "server"
          : "";
    state.pendingVersion = state.waitingWorker
      ? (state.waitingVersion || state.serverVersion || "")
      : serverUpdate
        ? state.serverVersion
        : "";
    state.checkedAt = new Date().toISOString();
    state.error = "";

    if (state.updateAvailable) {
      const noticeKey = state.pendingVersion || "pending";
      if (state.lastUpdateNotice !== noticeKey) {
        state.lastUpdateNotice = noticeKey;
        window.dispatchEvent(new CustomEvent("lf:pwa-update-available", {
          detail: getPwaState(),
        }));
      }
    }
  } catch (error) {
    state.error = error.message || "Could not check for updates.";
  } finally {
    state.checking = false;
    emit();
  }
  return getPwaState();
}

export async function applyUpdate() {
  if (state.updating) return false;
  state.updating = true;
  emit();
  const targetVersion = state.pendingVersion || state.serverVersion || state.appliedVersion;
  const waiting = state.waitingWorker || state.registration?.waiting || null;
  if (waiting) {
    await new Promise((resolve) => {
      let settled = false;
      const finish = () => {
        if (settled) return;
        settled = true;
        resolve();
      };
      navigator.serviceWorker?.addEventListener("controllerchange", finish, { once: true });
      window.setTimeout(finish, 3500);
      try {
        waiting.postMessage({ type: "SKIP_WAITING" });
      } catch (error) {
        finish();
      }
    });
  } else if ("caches" in window) {
    try {
      const keys = await caches.keys();
      await Promise.all(
        keys
          .filter((key) => key.startsWith("leadforge-cache-"))
          .map((key) => caches.delete(key)),
      );
    } catch (error) {
      /* Cache cleanup is best effort before reloading. */
    }
  }
  if (targetVersion) writeStoredVersion(targetVersion);
  state.updateAvailable = false;
  state.pendingVersion = "";
  state.waitingWorker = null;
  state.updating = false;
  emit();
  window.setTimeout(() => window.location.reload(), 150);
  return true;
}

export async function promptInstall() {
  const promptEvent = state.deferredPrompt;
  if (!promptEvent) return { outcome: "unavailable" };
  state.deferredPrompt = null;
  emit();
  try {
    await promptEvent.prompt();
    const choice = await promptEvent.userChoice;
    if (choice?.outcome === "accepted") {
      state.installed = true;
      state.standalone = true;
      clearInstallDismissal();
      emit();
    } else {
      dismissInstallPrompt();
    }
    return choice || { outcome: "dismissed" };
  } catch (error) {
    return { outcome: "dismissed" };
  }
}

function registerEvents() {
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    state.deferredPrompt = event;
    state.installed = false;
    state.standalone = isStandalone();
    emit();
    window.dispatchEvent(new CustomEvent("lf:pwa-install-available", {
      detail: getPwaState(),
    }));
  });

  window.addEventListener("appinstalled", () => {
    state.installed = true;
    state.standalone = true;
    state.deferredPrompt = null;
    clearInstallDismissal();
    emit();
    window.dispatchEvent(new CustomEvent("lf:pwa-installed", {
      detail: getPwaState(),
    }));
  });

  try {
    const media = window.matchMedia("(display-mode: standalone)");
    media.addEventListener?.("change", () => {
      state.standalone = isStandalone();
      if (state.standalone) state.installed = true;
      emit();
    });
  } catch (error) {
    /* Older browsers do not support display-mode change events. */
  }

  window.addEventListener("online", () => {
    checkForUpdates().catch(() => null);
  });
}

async function registerServiceWorker() {
  if (!("serviceWorker" in navigator)) return;
  try {
    const registration = await navigator.serviceWorker.register("/sw.js", {
      scope: "/",
      updateViaCache: "none",
    });
    state.registration = registration;
    if (registration.waiting) {
      await markWaiting(registration.waiting);
    }
    registration.addEventListener("updatefound", () => {
      const worker = registration.installing;
      if (!worker) return;
      worker.addEventListener("statechange", () => {
        if (worker.state === "installed" && navigator.serviceWorker.controller) {
          markWaiting(worker);
        }
      });
    });
    navigator.serviceWorker.addEventListener("controllerchange", () => {
      if (state.waitingWorker) {
        state.waitingWorker = null;
        emit();
      }
    });
  } catch (error) {
    state.error = error.message || "Service worker registration failed.";
    emit();
  }
}

export function initPwa() {
  if (state.initPromise) return state.initPromise;
  state.standalone = isStandalone();
  state.installed = state.standalone;
  registerEvents();
  state.initPromise = (async () => {
    await registerServiceWorker();
    await checkForUpdates();
    state.initialized = true;
    emit();
    return getPwaState();
  })();
  return state.initPromise;
}

export function getUpdateNoticeKey() {
  return UPDATE_NOTICE_KEY;
}
