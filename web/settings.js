import { qs } from "./lib/dom.js";
import { initThemeToggle } from "./lib/theme.js";
import { renderSettings } from "./views/settings.js";

document.addEventListener("DOMContentLoaded", () => {
  initThemeToggle(qs("#theme-toggle"));
  renderSettings(qs("#settings-root"));
});
