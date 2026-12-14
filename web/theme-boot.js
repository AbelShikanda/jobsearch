/* Apply the saved theme before the stylesheet paints. Keep this file tiny and
   dependency-free so there is no flash of the wrong theme. */
(function () {
  var allowed = ["midnight", "ivory", "signal"];
  var theme = "midnight";
  try {
    var saved = window.localStorage.getItem("lf-theme");
    if (allowed.indexOf(saved) !== -1) {
      theme = saved;
    }
  } catch (error) {
    /* localStorage can be blocked; Midnight remains the safe default. */
  }
  document.documentElement.setAttribute("data-theme", theme);
  var colors = { midnight: "#0b0f16", ivory: "#f6f1e7", signal: "#000000" };
  var meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", colors[theme] || colors.midnight);
})();
