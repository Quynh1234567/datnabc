/* Analytics: statistics of the results received in this session.
 * Every number is counted from the received records (f_q, A, 5/7 output, C/T counters).
 * Nothing is estimated; the page states the data source at the top.
 */
(function () {
  "use strict";

  var root = null, visible = false, rangeS = 300, timer = null;
  var STATUS = [
    { key: "exact", label: "Chính xác", hint: "A = 1, nằm trong phạm vi 32 bit", color: "var(--ok)" },
    { key: "exact_if_below", label: "Chính xác nếu f_q < 3,0", hint: "A = 0, tràn trên 3,0 thì không phát hiện được", color: "var(--accent-2)" },
    { key: "wrapped", label: "Bị tràn", hint: "f_q ≥ 2, mất giá trị, cờ vẫn đúng", color: "var(--warn)" },
    { key: "inconsistent", label: "Lệch mô hình", hint: "F và A không khớp với mô hình này", color: "var(--danger)" }
  ];

  function inRange() {
    var rs = Store.records;
    if (!rs.length || !rangeS) return rs.slice();
    var t0 = rs[rs.length - 1].t - rangeS * 1000;
    var i = rs.length - 1;
    while (i > 0 && rs[i - 1].t >= t0) i--;
    return rs.slice(i);
  }

  // generic vertical bar chart (one series) with hover tooltip
  function bars(host, bins, o) {
    host.innerHTML = "";
    var w = host.clientWidth, h = host.clientHeight;
    if (!w || !h) return;
    var m = { l: 46, r: 12, t: 12, b: 26 }, iw = w - m.l - m.r, ih = h - m.t - m.b;
    var svg = UI.svg("svg", { viewBox: "0 0 " + w + " " + h, role: "img", "aria-label": o.aria }, host);
    var yMax = o.yMax || Math.max.apply(null, bins.map(function (b) { return b.v; }).concat([1]));
    var x0 = o.xMin, x1 = o.xMax;
    var X = function (x) { return m.l + (x - x0) / (x1 - x0) * iw; };
    var Y = function (v) { return m.t + ih - v / yMax * ih; };
    var g = UI.svg("g", { "class": "grid" }, svg), ax = UI.svg("g", { "class": "axis" }, svg);
    for (var k = 0; k <= 4; k++) {
      var v = yMax * k / 4, y = Y(v);
      UI.svg("line", { x1: m.l, x2: m.l + iw, y1: y, y2: y }, g);
      UI.svg("text", { x: m.l - 8, y: y + 4, "text-anchor": "end" }, ax).textContent = o.yFmt(v);
    }
    (o.bands || []).forEach(function (b) {
      UI.svg("rect", { "class": "alarm-band", x: X(b[0]), y: m.t, width: Math.max(1, X(b[1]) - X(b[0])), height: ih }, svg);
    });
    o.xTicks.forEach(function (t) {
      UI.svg("text", { x: X(t[0]), y: h - 7, "text-anchor": t[2] || "middle" }, ax).textContent = t[1];
    });
    bins.forEach(function (b) {
      var bx = X(b.x0) + 1, bw = Math.max(1, X(b.x1) - X(b.x0) - 2);   // 2px gap between bars
      if (b.v > 0) {
        var top = Y(b.v), hh = m.t + ih - top;
        var r = Math.min(3, bw / 2, hh);
        var bar = UI.svg("path", { "class": "bar", d: "M" + bx + " " + (m.t + ih) + "V" + (top + r) + "Q" + bx + " " + top + " " + (bx + r) + " " + top +
          "H" + (bx + bw - r) + "Q" + (bx + bw) + " " + top + " " + (bx + bw) + " " + (top + r) + "V" + (m.t + ih) + "Z" }, svg);
        b._el = bar;
      }
      var hit = UI.svg("rect", { "class": "bar-hit", x: X(b.x0), y: m.t, width: Math.max(2, X(b.x1) - X(b.x0)), height: ih }, svg);
      hit.addEventListener("mousemove", function (e) { if (b._el) b._el.classList.add("is-hover"); UI.tip(e, b.tip); });
      hit.addEventListener("mouseleave", function () { if (b._el) b._el.classList.remove("is-hover"); UI.tip(null); });
    });
    if (o.thrX !== undefined && o.thrX >= x0 && o.thrX <= x1) {
      UI.svg("line", { "class": "thr", x1: X(o.thrX), x2: X(o.thrX), y1: m.t, y2: m.t + ih }, svg);
      UI.svg("text", { "class": "thr-label", x: X(o.thrX) + 6, y: m.t + 12 }, svg).textContent = "THR_Q";
    }
  }

  function empty(host, title, text) {
    host.innerHTML = '<div class="empty-state"><strong>' + UI.esc(title) + "</strong>" + UI.esc(text) + "</div>";
  }

  function render() {
    if (!visible) return;
    var rs = inRange(), n = rs.length;
    var span = n > 1 ? (rs[n - 1].t - rs[0].t) / 1000 : 0;
    var flags = 0, alarmPairs = 0, drops = 0, prevD = null, st = {};
    STATUS.forEach(function (s) { st[s.key] = 0; });
    rs.forEach(function (r) {
      flags += r.flag; alarmPairs += r.alarm;
      st[r.fqStatus] = (st[r.fqStatus] || 0) + 1;
      if (r.drop !== undefined && r.drop !== null) {
        if (prevD !== null) drops += (r.drop - prevD + 256) % 256;   // D is an 8-bit counter in the FPGA
        prevD = r.drop;
      }
    });
    var t0 = n ? rs[0].t / 1000 : 0;
    var evs = Store.events.filter(function (e) { return e.start_ts >= t0 - 0.001; });
    var hasD = rs.some(function (r) { return r.drop !== undefined; });

    var tiles = [
      ["Số kết quả", UI.num(n), span ? "trong " + UI.dur(span) : "trong khoảng đã chọn"],
      ["Cờ FPGA (A = 1)", UI.num(flags), UI.pct(flags, n) + " số kết quả"],
      ["Sự kiện báo động", UI.num(evs.length), "bắt đầu trong khoảng này"],
      ["Tỉ lệ đang báo động", UI.pct(alarmPairs, n), UI.num(alarmPairs) + " kết quả sau bộ lọc 5/7"],
      ["Tốc độ nhận", span ? UI.num((n - 1) / span, 2) : "—", "kết quả/s máy tính nhận được"],
      ["Cặp FPGA bỏ qua", hasD ? UI.num(drops) : "—", hasD ? "mức tăng của bộ đếm D" : "không có ở chế độ này"]
    ];
    root.querySelector("#anTiles").innerHTML = tiles.map(function (t) {
      return '<article class="card tile"><span class="k">' + t[0] + '</span><span class="v">' + t[1] + '</span><span class="s">' + t[2] + "</span></article>";
    }).join("");

    // ---- f_q distribution
    var fqs = rs.filter(function (r) { return r.fq !== null && r.fq !== undefined; }).map(function (r) { return r.fq; });
    var hostH = root.querySelector("#anHist");
    if (!fqs.length) empty(hostH, "Chưa có điểm nào giải mã được", "Đang chờ kết quả.");
    else {
      var lo = Math.floor(Math.min.apply(null, fqs.concat([Demo.THR_Q])) * 10) / 10 - 0.1;
      var hi = Math.ceil(Math.max.apply(null, fqs) * 10) / 10 + 0.1;
      var step = (hi - lo) > 4 ? 0.2 : 0.1, nb = Math.round((hi - lo) / step);
      var bins = [];
      for (var i = 0; i < nb; i++) bins.push({ x0: lo + i * step, x1: lo + (i + 1) * step, v: 0 });
      fqs.forEach(function (v) { var k = Math.min(nb - 1, Math.max(0, Math.floor((v - lo) / step))); bins[k].v++; });
      bins.forEach(function (b) {
        b.tip = '<span class="m">' + UI.score(b.x0) + " … " + UI.score(b.x1) + "</span><br>" + UI.num(b.v) +  " kết quả (" + UI.pct(b.v, fqs.length) + ")";
      });
      var ticks = [], ts = (hi - lo) > 4 ? 1 : 0.5;
      for (var t = Math.ceil(lo / ts) * ts; t <= hi + 1e-9; t += ts) ticks.push([t, (t > 0 ? "+" : t < 0 ? "−" : "") + UI.fix(Math.abs(t), 1)]);
      bars(hostH, bins, { xMin: lo, xMax: hi, xTicks: ticks, thrX: Demo.THR_Q, yFmt: function (v) { return UI.num(v); },
                          aria: "Biểu đồ phân bố điểm quyết định đã giải mã" });
    }
    var excluded = n - fqs.length;
    root.querySelector("#anHistNote").textContent = excluded
      ? excluded +  " kết quả bị bỏ ra vì không giải mã được f_q (xem mục trạng thái giải mã)."
      : "Mọi kết quả trong khoảng này đều giải mã được.";

    // ---- decode status
    root.querySelector("#anStatus").innerHTML = STATUS.map(function (s) {
      var c = st[s.key] || 0;
      return '<div class="sb-row"><span class="lab">' + UI.esc(s.label) + "<small>" + UI.esc(s.hint) + '</small></span>' +
        '<span class="sb-track"><span class="sb-fill" style="display:block;width:' + (n ? (100 * c / n) : 0) + "%;background:" + s.color + '"></span></span>' +
        '<span class="cnt">' + UI.num(c) + " · " + UI.pct(c, n) + "</span></div>";
    }).join("");

    // ---- flag rate over time
    var hostT = root.querySelector("#anTime");
    if (n < 2) empty(hostT, "Chưa đủ kết quả", "Cần ít nhất hai kết quả.");
    else {
      var bs = span <= 90 ? 5 : span <= 600 ? 15 : span <= 1800 ? 60 : 300;
      var start = rs[0].t / 1000, end = rs[n - 1].t / 1000, nbk = Math.max(1, Math.ceil((end - start + 1e-6) / bs));
      var bk = [];
      for (var j = 0; j < nbk; j++) bk.push({ x0: j * bs, x1: (j + 1) * bs, n: 0, f: 0, a: 0 });
      rs.forEach(function (r) { var b = bk[Math.min(nbk - 1, Math.floor((r.t / 1000 - start) / bs))]; b.n++; b.f += r.flag; b.a += r.alarm; });
      var bands = [];
      bk.forEach(function (b) {
        b.v = b.n ? 100 * b.f / b.n : 0;
        if (b.a) bands.push([b.x0, b.x1]);
        b.tip = '<span class="m">' + UI.hms((start + b.x0) * 1000) + "–" + UI.hms((start + b.x1) * 1000) + "</span><br>" +
          b.n + " kết quả · " + b.f + " bị gắn cờ (" + (b.n ? b.v.toFixed(0) : 0) + " %)<br>" + (b.a ? b.a + " đang báo động" : '<span class="mute">không báo động</span>');
      });
      var xt = [[0, UI.hms(start * 1000), "start"], [nbk * bs, UI.hms(end * 1000), "end"]];
      bars(hostT, bk, { xMin: 0, xMax: nbk * bs, xTicks: xt, yMax: 100, bands: bands, yFmt: function (v) { return v.toFixed(0) + "%"; },
                        aria: "Tỉ lệ kết quả bị FPGA gắn cờ theo từng khoảng thời gian" });
      root.querySelector("#anTimeSub").textContent = "Tỉ lệ kết quả có cờ FPGA A = 1 trong mỗi " + bs + " s. Dải đỏ: bộ lọc 5/7 đang báo động trong khoảng đó.";
    }

    // ---- FPGA timing from the C / T counters
    var tm = rs.filter(function (r) { return r.cyclesMs !== null && r.cyclesMs !== undefined && r.cycles > 0; });
    var hostP = root.querySelector("#anTiming"), tilesP = root.querySelector("#anTimingTiles");
    if (!tm.length) {
      tilesP.innerHTML = "";
      var why = !Store.viaBackend || Store.sourceKind === "synthetic" || Store.sourceKind === "browser"
        ? "Dữ liệu giả lập không có bộ đếm thời gian xử lý (C và T bằng 0)."
        : "C và T là số chu kỳ. Muốn đổi ra mili giây cần biết xung nhịp: lấy từ dòng SD sau khi reset bo, hoặc từ ô xung nhịp ở trang Cài đặt.";
      empty(hostP, "Chưa có số liệu thời gian", why);
    } else {
      var hs = tm.map(function (r) { return r.cyclesMs; }), lt = tm.filter(function (r) { return r.latencyMs !== null; }).map(function (r) { return r.latencyMs; });
      var q = function (a, p) { var v = UI.quantile(a, p); return v === null ? "—" : UI.fix(v, 2); };
      tilesP.innerHTML = [["Khối HS, trung vị", q(hs, 0.5) + " ms"], ["Khối HS, phân vị 95", q(hs, 0.95) + " ms"], ["Khối HS, lớn nhất", UI.num(Math.max.apply(null, hs), 2) + " ms"],
        ["Khung → cờ, trung vị", (lt.length ? q(lt, 0.5) : "—") + " ms"], ["Khung → cờ, lớn nhất", (lt.length ? UI.num(Math.max.apply(null, lt), 2) : "—") + " ms"],
        ["Xung nhịp dùng để đổi", (tm[tm.length - 1].clockMhz || "—") + " MHz"]].map(function (t) {
        return '<article class="card tile"><span class="k">' + t[0] + '</span><span class="v">' + t[1] + "</span></article>";
      }).join("");
      var lo2 = Math.floor(Math.min.apply(null, hs) * 2) / 2, hi2 = Math.ceil(Math.max.apply(null, hs) * 2) / 2 + 0.5;
      var st2 = (hi2 - lo2) > 10 ? 1 : (hi2 - lo2) > 3 ? 0.25 : 0.05, nb2 = Math.max(1, Math.round((hi2 - lo2) / st2));
      var b2 = [];
      for (var u = 0; u < nb2; u++) b2.push({ x0: lo2 + u * st2, x1: lo2 + (u + 1) * st2, v: 0 });
      hs.forEach(function (v) { b2[Math.min(nb2 - 1, Math.max(0, Math.floor((v - lo2) / st2)))].v++; });
      b2.forEach(function (b) { b.tip = '<span class="m">' + UI.fix(b.x0, 2) + "–" + UI.fix(b.x1, 2) + " ms</span><br>" + b.v + " kết quả"; });
      bars(hostP, b2, { xMin: lo2, xMax: lo2 + nb2 * st2, xTicks: [[lo2, UI.fix(lo2, 2) + " ms", "start"], [lo2 + nb2 * st2, UI.fix(lo2 + nb2 * st2, 2) + " ms", "end"]],
                        yFmt: function (v) { return UI.num(v); }, aria: "Phân bố thời gian khối HS của từng cặp khung" });
    }
    root.querySelector("#anTimingSrc").textContent = tm.length
      ? "Lấy từ bộ đếm chu kỳ của FPGA: C (khối HS) và T (từ lúc nhận đủ khung thứ hai tới lúc có cờ), có trong mỗi dòng UART."
      : "";
  }

  function loadFullHistory() {
    if (!Store.viaBackend) return;
    fetch("api/history?limit=20000", { cache: "no-store" }).then(function (r) { return r.json(); }).then(function (d) {
      Store.setHistory(d.records.map(BackendSource.map));
    }).catch(function () {});
  }

  function build(el) {
    root = el;
    el.innerHTML =
      '<header class="page-head"><div><h2>Thống kê</h2><p>Thống kê các kết quả nhận được trong phiên này. Chỉ đếm từ dữ liệu đã nhận, không ước lượng.</p></div>' +
      '<div class="toolbar"><div class="seg" role="group" aria-label="Khoảng thời gian">' +
      '<button type="button" data-r="60" aria-pressed="false">1 phút</button><button type="button" data-r="300" aria-pressed="true">5 phút</button>' +
      '<button type="button" data-r="900" aria-pressed="false">15 phút</button><button type="button" data-r="0" aria-pressed="false">Cả phiên</button></div></div></header>' +
      '<section class="tiles" id="anTiles" aria-label="Tóm tắt"></section>' +
      '<section class="grid-2e">' +
      '<article class="card panel"><header class="panel-head"><div><h2>Phân bố điểm quyết định</h2><p class="panel-sub">Các giá trị f<sub>q</sub> giải mã được, đường nét đứt = THR_Q (−0,897).</p></div></header>' +
      '<div class="plot" id="anHist"></div><p class="note" id="anHistNote"></p></article>' +
      '<article class="card panel"><header class="panel-head"><div><h2>Trạng thái giải mã trường F</h2><p class="panel-sub">Trường F trong dòng UART chỉ chứa 32 bit thấp của f<sub>q</sub>. Cờ A của FPGA không bị ảnh hưởng.</p></div></header>' +
      '<div class="statusbars" id="anStatus"></div></article></section>' +
      '<section class="card panel"><header class="panel-head"><div><h2>Cờ FPGA theo thời gian</h2><p class="panel-sub" id="anTimeSub"></p></div></header><div class="plot" id="anTime"></div></section>' +
      '<section class="card panel"><header class="panel-head"><div><h2>Thời gian xử lý trên FPGA</h2><p class="panel-sub" id="anTimingSrc"></p></div></header>' +
      '<div class="tiles" id="anTimingTiles" style="margin-bottom:14px"></div><div class="plot" id="anTiming"></div></section>';
    el.querySelectorAll("[data-r]").forEach(function (b) {
      b.addEventListener("click", function () {
        rangeS = Number(b.getAttribute("data-r"));
        el.querySelectorAll("[data-r]").forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
        render();
      });
    });
    window.addEventListener("resize", function () { if (visible) render(); });
  }

  Store.on("history", render);
  Store.on("reset", render);

  window.AnalyticsPage = {
    show: function (el) {
      if (!root) build(el);
      visible = true;
      loadFullHistory();
      render();
      clearInterval(timer);
      timer = setInterval(render, 2000);
    },
    hide: function () { visible = false; clearInterval(timer); UI.tip(null); }
  };
})();
