/* Theme persistence and the topbar theme control. */
import { icon, qs } from "./dom.js";

export const THEMES = [
  { id: "midnight", label: "Midnight", icon: "moon" },
  { id: "ivory", label: "Ivory", icon: "sun" },
  { id: "signal", label: "Signal", icon: "spark" },
];

const STORAGE_KEY = "lf-theme";
const THEME_COLORS = {
  midnight: "#0b0f16",
  ivory: "#f6f1e7",
  signal: "#000000",
};

export function getTheme() {
  const current = document.documentElement.getAttribute("data-theme");
  return THEMES.some((theme) => theme.id === current) ? current : "midnight";
}

export function syncThemeColor(themeId) {
  const color = THEME_COLORS[themeId] || THEME_COLORS.midnight;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", color);
}

export function applyTheme(themeId) {
  const theme = THEMES.find((item) => item.id === themeId) || THEMES[0];
  document.documentElement.setAttribute("data-theme", theme.id);
  syncThemeColor(theme.id);
  try {
    window.localStorage.setItem(STORAGE_KEY, theme.id);
  } catch (error) {
    /* The visual theme still applies for this session. */
  }
  document.dispatchEvent(new CustomEvent("lf:theme", { detail: theme }));
  return theme;
}

export function cycleTheme() {
  const current = getTheme();
  const index = THEMES.findIndex((theme) => theme.id === current);
  return applyTheme(THEMES[(index + 1) % THEMES.length].id);
}

function syncButton(button, theme) {
  if (!button) return;
  button.innerHTML = icon(theme.icon, 17);
  button.title = `Theme: ${theme.label}. Click to switch.`;
  button.setAttribute("aria-label", `Theme: ${theme.label}. Switch theme.`);
  button.dataset.theme = theme.id;
}

export function initThemeToggle(button = qs("#theme-toggle")) {
  if (!button) return;
  let theme = THEMES.find((item) => item.id === getTheme()) || THEMES[0];
  syncThemeColor(theme.id);
  syncButton(button, theme);
  button.addEventListener("click", () => {
    theme = cycleTheme();
    syncButton(button, theme);
  });
  document.addEventListener("lf:theme", (event) => {
    theme = event.detail;
    syncButton(button, theme);
  });
}
