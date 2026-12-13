import { qs } from "./lib/dom.js";
import { initThemeToggle } from "./lib/theme.js";
import { renderLeads } from "./views/leads.js";

document.addEventListener("DOMContentLoaded", () => {
  initThemeToggle(qs("#theme-toggle"));
  renderLeads(qs("#leads-root"));
});
