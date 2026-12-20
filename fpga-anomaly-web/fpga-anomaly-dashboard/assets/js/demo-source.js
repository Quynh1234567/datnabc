/* DEMO data source.
 * Produces one record per frame pair at the nominal camera rate (12.5 pairs/s):
 *   { t, pair, fq, flag, alarm }
 *   fq    – decision score (float, already divided by 2^30). SIMULATED.
 *   flag  – FPGA anomaly flag = fq < THR_Q (same rule the FPGA applies).
 *   alarm – 5/7 alarm, simulated here the same way alarm57.v computes it on the FPGA
 *           (on at >= 5 of the last 7 flags, off at <= 1). With a real board the alarm is L from the FPGA.
 */
(function () {
  "use strict";

  // Threshold from ocsvm_params.vh: THR_Q = -962899585 (Q30)
  var THR_Q_RAW = -962899585;
  var THR_Q = THR_Q_RAW / 1073741824; // ≈ -0.8968

  var RATE_HZ = 12.5;
  var PERIOD_MS = 1000 / RATE_HZ;

  function FiveOfSeven() {
    this.buf = [];
    this.on = 0;
  }
  FiveOfSeven.prototype.push = function (flag) {
    this.buf.push(flag ? 1 : 0);
    if (this.buf.length > 7) this.buf.shift();
    var s = 0;
    for (var i = 0; i < this.buf.length; i++) s += this.buf[i];
    if (!this.on && s >= 5) this.on = 1;           // bật khi ≥ 5/7, tắt khi ≤ 1/7 (như alarm57.v trên FPGA)
    else if (this.on && s <= 1) this.on = 0;
    return { count: s, window: this.buf.length, alarm: this.on ? 1 : 0 };
  };

  // Simple scripted scene: long normal stretches, short anomaly episodes.
  function Scene() {
    this.mode = "normal";
    this.left = 260 + Math.random() * 200; // pairs until the next change
    this.base = 0.9;
    this.noise = 0;
  }
  Scene.prototype.next = function () {
    if (--this.left <= 0) {
      if (this.mode === "normal") {
        this.mode = "anomaly";
        this.left = 45 + Math.random() * 50;
      } else {
        this.mode = "normal";
        this.left = 300 + Math.random() * 260;
      }
    }
    var target = this.mode === "anomaly" ? -2.1 : 0.75;
    this.base += (target - this.base) * (this.mode === "anomaly" ? 0.18 : 0.08);
    // AR(1) noise so the curve looks like a sensor trace, not white noise
    this.noise = this.noise * 0.7 + (Math.random() - 0.5) * 0.55;
    // rare isolated dips in normal mode: show that a single flag does not trigger the 5/7 alarm
    var spike = (this.mode === "normal" && Math.random() < 0.012) ? -(1.2 + Math.random() * 0.9) : 0;
    return this.base + this.noise + spike;
  };

  function DemoSource() {
    this.timer = null;
    this.pair = 0;
    this.filter = new FiveOfSeven();
    this.scene = new Scene();
    this.listeners = [];
  }
  DemoSource.prototype.onPair = function (fn) { this.listeners.push(fn); };
  DemoSource.prototype.tick = function () {
    var fq = this.scene.next();
    var flag = fq < THR_Q ? 1 : 0;
    var f = this.filter.push(flag);
    var rec = {
      t: Date.now(),
      pair: ++this.pair,
      fq: fq,
      flag: flag,
      votes: f.count,
      alarm: f.alarm,
      scene: this.scene.mode,
      demo: true
    };
    for (var i = 0; i < this.listeners.length; i++) this.listeners[i](rec);
  };
  DemoSource.prototype.start = function () {
    if (this.timer) return;
    var self = this;
    this.timer = setInterval(function () { self.tick(); }, PERIOD_MS);
  };
  DemoSource.prototype.stop = function () {
    clearInterval(this.timer);
    this.timer = null;
  };
  DemoSource.prototype.running = function () { return !!this.timer; };

  window.Demo = {
    THR_Q: THR_Q,
    THR_Q_RAW: THR_Q_RAW,
    RATE_HZ: RATE_HZ,
    Source: DemoSource
  };
})();
