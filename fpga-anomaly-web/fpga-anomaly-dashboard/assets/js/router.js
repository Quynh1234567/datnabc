/* Hash router: #/dashboard, #/analytics, #/events, #/hardware, #/settings */
(function () {
  "use strict";

  var pages = {
    dashboard: null,
    analytics: window.AnalyticsPage,
    events: window.EventsPage,
    hardware: window.HardwarePage,
    settings: window.SettingsPage
  };
  var current = null;

  function show() {
    var name = (location.hash.replace(/^#\/?/, "") || "dashboard").split("?")[0];
    if (!(name in pages)) name = "dashboard";
    if (name === current) return;
    if (current && pages[current] && pages[current].hide) pages[current].hide();
    current = name;
    var all = document.querySelectorAll(".page");
    for (var i = 0; i < all.length; i++) all[i].hidden = all[i].id !== "page-" + name;
    var links = document.querySelectorAll(".nav-item[data-page]");
    for (var j = 0; j < links.length; j++) {
      var on = links[j].getAttribute("data-page") === name;
      links[j].classList.toggle("is-active", on);
      if (on) links[j].setAttribute("aria-current", "page"); else links[j].removeAttribute("aria-current");
    }
    var el = document.getElementById("page-" + name);
    document.getElementById("pageCrumb").textContent = name === "dashboard" ? "" : "/ " + el.getAttribute("data-title");
    document.title = el.getAttribute("data-title") + " · Phát hiện bất thường video trên FPGA";
    if (pages[name] && pages[name].show) pages[name].show(el);
    if (name === "dashboard" && window.DashboardPage) window.DashboardPage.show();
    window.scrollTo(0, 0);
  }

  window.addEventListener("hashchange", show);
  show();
})();
