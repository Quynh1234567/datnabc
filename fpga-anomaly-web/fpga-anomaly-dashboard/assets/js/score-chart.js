/* SVG line chart for the decision score f_q.
 * Draws: horizontal grid, threshold line THR_Q, red bands where the 5/7 alarm is on,
 * red dots for pairs with FPGA flag = 1, and the f_q line. No external libraries.
 */
(function () {
  "use strict";
  var NS = "http://www.w3.org/2000/svg";

  function el(name, attrs, parent) {
    var n = document.createElementNS(NS, name);
    for (var k in attrs) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  }

  function ScoreChart(host, opts) {
    this.host = host;
    this.windowMs = opts.windowMs || 30000;
    this.thr = opts.thr;
    this.yMin = -3;
    this.yMax = 2;
    this.data = [];
    this.demo = true;
    this.svg = el("svg", { preserveAspectRatio: "none" }, host);
    var self = this;
    this.resize = function () { self.render(); };
    window.addEventListener("resize", this.resize);
  }

  ScoreChart.prototype.push = function (rec) {
    this.data.push(rec);
    var cutoff = rec.t - this.windowMs - 1000;
    while (this.data.length && this.data[0].t < cutoff) this.data.shift();
  };

  ScoreChart.prototype.clear = function () { this.data = []; this.render(); };

  ScoreChart.prototype.render = function () {
    var w = this.host.clientWidth, h = this.host.clientHeight;
    if (!w || !h) return;
    var m = { l: 44, r: 12, t: 10, b: 24 };
    var iw = w - m.l - m.r, ih = h - m.t - m.b;
    var svg = this.svg;
    svg.setAttribute("viewBox", "0 0 " + w + " " + h);
    while (svg.firstChild) svg.removeChild(svg.firstChild);

    var now = this.data.length ? this.data[this.data.length - 1].t : Date.now();
    var t0 = now - this.windowMs;
    var yMin = this.yMin, yMax = this.yMax;
    function X(t) { return m.l + ((t - t0) / (now - t0)) * iw; }
    function Y(v) { v = Math.max(yMin, Math.min(yMax, v)); return m.t + (1 - (v - yMin) / (yMax - yMin)) * ih; }

    // grid + y axis
    var grid = el("g", { "class": "grid" }, svg);
    var axis = el("g", { "class": "axis" }, svg);
    for (var v = yMin; v <= yMax; v += 1) {
      var y = Y(v);
      el("line", { x1: m.l, x2: m.l + iw, y1: y, y2: y, "class": v === 0 ? "zero" : "" }, grid);
      var tx = el("text", { x: m.l - 8, y: y + 4, "text-anchor": "end" }, axis);
      tx.textContent = (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(1).replace(".", ",");
    }
    // x axis: seconds ago
    var span = this.windowMs / 1000, stepS = span <= 30 ? 5 : span <= 60 ? 10 : 20;
    for (var s = 0; s <= span; s += stepS) {
      var x = X(now - s * 1000);
      var lab = el("text", { x: x, y: h - 6, "text-anchor": s === 0 ? "end" : "middle" }, axis);
      lab.textContent = s === 0 ? "bây giờ" : "−" + s + " s";
    }

    var clip = "clip-" + Math.random().toString(36).slice(2, 7);
    var defs = el("defs", {}, svg);
    var cp = el("clipPath", { id: clip }, defs);
    el("rect", { x: m.l, y: m.t, width: iw, height: ih }, cp);
    var plot = el("g", { "clip-path": "url(#" + clip + ")" }, svg);

    // alarm bands (5/7 filter on)
    var d = this.data, i, start = null;
    for (i = 0; i < d.length; i++) {
      if (d[i].alarm && start === null) start = d[i].t;
      var endHere = start !== null && (!d[i].alarm || i === d.length - 1);
      if (endHere) {
        var end = d[i].alarm ? d[i].t : d[i].t;
        el("rect", { "class": "alarm-band", x: X(start), y: m.t, width: Math.max(1, X(end) - X(start)), height: ih }, plot);
        start = null;
      }
    }

    // threshold
    var ty = Y(this.thr);
    el("line", { "class": "thr", x1: m.l, x2: m.l + iw, y1: ty, y2: ty }, plot);
    var tl = el("text", { "class": "thr-label", x: m.l + 6, y: ty - 6 }, svg);
    tl.textContent = "THR_Q −0,897";

    // score line
    // a null fq (F overflowed 32 bits) breaks the line instead of drawing a wrong value
    var p = "", pen = false;
    for (i = 0; i < d.length; i++) {
      if (d[i].fq === null || d[i].fq === undefined) { pen = false; continue; }
      p += (pen ? "L" : "M") + X(d[i].t).toFixed(1) + " " + Y(d[i].fq).toFixed(1);
      pen = true;
    }
    if (p) el("path", { "class": "score", d: p }, plot);
    // flag markers (FPGA flag A); placed on the threshold line when fq is unknown
    for (i = 0; i < d.length; i++) {
      if (d[i].flag) el("circle", { "class": "flag-pt", cx: X(d[i].t), cy: Y(d[i].fq === null || d[i].fq === undefined ? this.thr : d[i].fq), r: 2.6 }, plot);
    }

    // watermark
    if (this.demo) {
      var wm = el("text", { "class": "demo-wm", x: m.l + iw - 6, y: m.t + 14, "text-anchor": "end" }, svg);
      wm.textContent = "DỮ LIỆU DEMO";
    }
  };

  window.ScoreChart = ScoreChart;
})();
