import { qs } from "./lib/dom.js";
import { initThemeToggle } from "./lib/theme.js";
import { renderSetup } from "./views/setup.js";

document.addEventListener("DOMContentLoaded", () => {
  initThemeToggle(qs("#theme-toggle"));
  renderSetup(qs("#setup-root"));
});
