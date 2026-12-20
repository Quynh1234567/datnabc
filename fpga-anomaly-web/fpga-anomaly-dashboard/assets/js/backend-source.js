/* Data source backed by the FastAPI server (WebSocket /ws).
 * Same interface as Demo.Source (onPair, start, stop, running) plus onStatus / onReset.
 * Records are mapped to the fields the page already uses:
 *   t (ms), pair, fq (may be null when F overflowed), flag (FPGA A), votes, alarm, window_size.
 * The PC never recomputes the score: everything shown comes from the backend.
 */
(function () {
  "use strict";

  function BackendSource(url) {
    this.url = url;
    this.ws = null;
    this.listeners = [];
    this.statusListeners = [];
    this.resetListeners = [];
    this.helloListeners = [];
    this.eventListeners = [];
    this.frameListeners = [];
    this.recListeners = [];
    this.paused = false;
    this.closedByUser = false;
    this.retryMs = 1000;
  }

  BackendSource.map = function (r) {
    return {
      t: Math.round(r.timestamp * 1000),
      pair: r.n,
      seq: r.seq,
      fq: r.fq,
      fqStatus: r.fq_status,
      fqHex: r.fq_hex,
      flag: r.flag,
      votes: r.votes,
      windowSize: r.window_size,
      alarm: r.alarm,
      drop: r.drop,
      rx: r.rx,
      mode: r.mode,
      demo: r.demo,
      scene: r.alarm ? "anomaly" : "normal",
      raw: r.raw_line,
      cycles: r.cycles,
      latencyCycles: r.latency_cycles,
      cyclesMs: r.cycles_ms,
      latencyMs: r.latency_ms,
      clockMhz: r.clock_mhz,
      sat: r.sat,
      zsum: r.zsum,
      zvPresent: r.zv_present,
      zvMatch: r.zv_zsum_match,
      fqRaw: r.fq_raw_signed
    };
  };

  BackendSource.prototype.onPair = function (fn) { this.listeners.push(fn); };
  BackendSource.prototype.onStatus = function (fn) { this.statusListeners.push(fn); };
  BackendSource.prototype.onReset = function (fn) { this.resetListeners.push(fn); };
  BackendSource.prototype.onHello = function (fn) { this.helloListeners.push(fn); };
  BackendSource.prototype.onEvent = function (fn) { this.eventListeners.push(fn); };
  BackendSource.prototype.onFrame = function (fn) { this.frameListeners.push(fn); };
  BackendSource.prototype.onRec = function (fn) { this.recListeners.push(fn); };

  BackendSource.prototype._emit = function (list, v) { for (var i = 0; i < list.length; i++) list[i](v); };

  BackendSource.prototype.connect = function () {
    var self = this;
    var ws;
    try { ws = new WebSocket(this.url); } catch (e) { this._retry(); return; }
    this.ws = ws;
    ws.onopen = function () { self.retryMs = 1000; };
    ws.onmessage = function (ev) {
      var m;
      try { m = JSON.parse(ev.data); } catch (e) { return; }
      if (m.type === "hello") {
        self._emit(self.statusListeners, m.status);
        self._emit(self.helloListeners, { status: m.status, history: (m.history || []).map(BackendSource.map), events: m.events || [], config: m.config || null });
      } else if (m.type === "status") {
        self._emit(self.statusListeners, m.data);
      } else if (m.type === "reset") {
        self._emit(self.resetListeners, m);
        self._emit(self.statusListeners, m.status);
      } else if (m.type === "frame" && !self.paused) {
        self._emit(self.frameListeners, m.data);
      } else if (m.type === "rec") {
        self._emit(self.recListeners, m.data);
      } else if (m.type === "event") {
        self._emit(self.eventListeners, m.data);
      } else if (m.type === "record" && !self.paused) {
        self._emit(self.listeners, BackendSource.map(m.data));
      }
    };
    ws.onclose = function () {
      self._emit(self.statusListeners, { backendDown: true });
      if (!self.closedByUser) self._retry();
    };
  };

  BackendSource.prototype._retry = function () {
    var self = this;
    setTimeout(function () { if (!self.closedByUser) self.connect(); }, this.retryMs);
    this.retryMs = Math.min(this.retryMs * 2, 8000);
  };

  // pause/resume only freeze the view; the backend keeps reading the UART
  BackendSource.prototype.start = function () {
    if (!this.ws) { this.closedByUser = false; this.connect(); }
    this.paused = false;
  };
  BackendSource.prototype.stop = function () { this.paused = true; };
  BackendSource.prototype.running = function () { return !this.paused; };

  // Resolve to a BackendSource if the page is served by the backend, else null.
  BackendSource.detect = function (timeoutMs) {
    return new Promise(function (resolve) {
      if (!/^https?:$/.test(location.protocol) || typeof fetch !== "function") { resolve(null); return; }
      var done = false;
      var timer = setTimeout(function () { if (!done) { done = true; resolve(null); } }, timeoutMs || 1500);
      fetch("api/status", { cache: "no-store" }).then(function (r) {
        if (!r.ok) throw new Error("status " + r.status);
        return r.json();
      }).then(function (st) {
        if (done) return;
        done = true; clearTimeout(timer);
        var proto = location.protocol === "https:" ? "wss://" : "ws://";
        var base = location.pathname.replace(/[^/]*$/, "");
        resolve({ source: new BackendSource(proto + location.host + base + "ws"), status: st });
      }).catch(function () { if (!done) { done = true; clearTimeout(timer); resolve(null); } });
    });
  };

  window.BackendSource = BackendSource;
})();
