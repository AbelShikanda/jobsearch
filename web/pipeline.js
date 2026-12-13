import { qs } from "./lib/dom.js";
import { initThemeToggle } from "./lib/theme.js";
import { renderPipeline } from "./views/pipeline.js";

document.addEventListener("DOMContentLoaded", () => {
  initThemeToggle(qs("#theme-toggle"));
  renderPipeline(qs("#pipeline-root"));
});
