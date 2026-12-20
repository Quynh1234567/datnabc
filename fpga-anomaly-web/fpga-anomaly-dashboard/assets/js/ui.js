/* Small shared helpers for the pages: formatting, escaping, chart tooltip, CSV download. */
(function () {
  "use strict";

  function pad(n, w) { n = String(n); while (n.length < (w || 2)) n = "0" + n; return n; }

  var UI = {
    pad: pad,
    state: function (s) {
      return { open: "đang mở", opening: "đang mở cổng", starting: "đang khởi động", disconnected: "mất kết nối",
               reconnecting: "đang nối lại", closed: "đã đóng", error: "lỗi" }[s] || s || "—";
    },
    // number with a Vietnamese decimal comma
    fix: function (v, d) { return Number(v).toFixed(d).replace(".", ","); },
    esc: function (s) {
      return String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, function (c) {
        return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
      });
    },
    hms: function (ms) { var d = new Date(ms); return pad(d.getHours()) + ":" + pad(d.getMinutes()) + ":" + pad(d.getSeconds()); },
    dateTime: function (ms) {
      var d = new Date(ms);
      return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()) + " " + UI.hms(ms) + "." + pad(d.getMilliseconds(), 3);
    },
    dur: function (s) {
      if (s === null || s === undefined || isNaN(s)) return "—";
      if (s < 60) return s.toFixed(1).replace(".", ",") + " s";
      var m = Math.floor(s / 60);
      return m + " phút " + Math.round(s - m * 60) + " s";
    },
    score: function (v) { return v === null || v === undefined ? "—" : (v >= 0 ? "+" : "−") + UI.fix(Math.abs(v), 3); },
    num: function (v, d) { return v === null || v === undefined || isNaN(v) ? "—" : Number(v).toLocaleString("vi-VN", { maximumFractionDigits: d === undefined ? 0 : d, minimumFractionDigits: d === undefined ? 0 : d }); },
    pct: function (a, b) { return b ? (100 * a / b).toFixed(1).replace(".", ",") + " %" : "—"; },
    quantile: function (arr, q) {
      if (!arr.length) return null;
      var s = arr.slice().sort(function (a, b) { return a - b; });
      var pos = (s.length - 1) * q, lo = Math.floor(pos), hi = Math.ceil(pos);
      return s[lo] + (s[hi] - s[lo]) * (pos - lo);
    },
    sourceBadge: function () {
      var live = Store.mode === "live";
      return '<span class="pill ' + (live ? "pill-ok" : "pill-warn") + '"><span class="dot ' + (live ? "dot-ok" : "dot-warn") +
        '" aria-hidden="true"></span>' + UI.esc(Store.sourceLabel()) + "</span>";
    },
    downloadCsv: function (name, header, rows) {
      var q = function (v) { v = v === null || v === undefined ? "" : String(v); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; };
      var text = [header.map(q).join(",")].concat(rows.map(function (r) { return r.map(q).join(","); })).join("\r\n");
      var a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
      a.download = name;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
    },
    // Shared floating tooltip for SVG charts: call UI.tip(evt, html) on move, UI.tip(null) on leave
    tip: function (evt, html) {
      var el = document.getElementById("chartTip");
      if (!evt) { el.hidden = true; return; }
      el.innerHTML = html;
      el.hidden = false;
      var x = evt.clientX + 14, y = evt.clientY + 14;
      var r = el.getBoundingClientRect();
      if (x + r.width > window.innerWidth - 8) x = evt.clientX - r.width - 14;
      if (y + r.height > window.innerHeight - 8) y = evt.clientY - r.height - 14;
      el.style.left = x + "px"; el.style.top = y + "px";
    },
    svg: function (name, attrs, parent) {
      var n = document.createElementNS("http://www.w3.org/2000/svg", name);
      for (var k in attrs) n.setAttribute(k, attrs[k]);
      if (parent) parent.appendChild(n);
      return n;
    }
  };

  window.UI = UI;
})();
