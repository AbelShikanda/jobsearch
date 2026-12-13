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
})();
