/* Shared client-side state for every page.
 * Fed by app.js from either the backend WebSocket or the in-browser demo.
 * Pages only read from here; nothing in the browser recomputes the OC-SVM.
 */
(function () {
  "use strict";

  var MAX_RECORDS = 20000;
  var listeners = {};

  var Store = {
    version: "2026-12-14.1",   // must match VERSION in backend/app/main.py
    viaBackend: false,
    mode: "demo",            // "demo" | "live"
    sourceKind: "browser",   // browser | synthetic | replay | serial
    sourceFile: null,
    status: null,
    config: null,
    records: [],
    events: [],              // sorted by id
    localEvents: false,      // true when events are derived in the browser (no backend)
    _open: null,
    _nextId: 1,

    on: function (name, fn) { (listeners[name] = listeners[name] || []).push(fn); },
    emit: function (name, v) { var l = listeners[name] || []; for (var i = 0; i < l.length; i++) l[i](v); },

    normalize: function (r) {
      if (r.fqStatus === undefined) r.fqStatus = r.flag ? "exact" : "exact_if_below";
      return r;
    },

    reset: function () {
      this.records = []; this.events = []; this._open = null; this._nextId = 1;
      this.emit("reset");
    },

    setHistory: function (list) {
      this.records = list.map(this.normalize).slice(-MAX_RECORDS);
      if (this.localEvents) { this.events = []; this._open = null; for (var i = 0; i < this.records.length; i++) this._derive(this.records[i]); }
      this.emit("history");
    },

    addRecord: function (r) {
      this.normalize(r);
      this.records.push(r);
      if (this.records.length > MAX_RECORDS) this.records.splice(0, this.records.length - MAX_RECORDS);
      if (this.localEvents) this._derive(r);
      this.emit("record", r);
    },

    setEvents: function (list) {
      this.events = list.slice().sort(function (a, b) { return a.id - b.id; });
      this.emit("events");
    },

    upsertEvent: function (ev) {
      for (var i = this.events.length - 1; i >= 0; i--) {
        if (this.events[i].id === ev.id) { this.events[i] = ev; this.emit("events"); return; }
      }
      this.events.push(ev);
      this.emit("events");
    },

    setStatus: function (st) {
      if (!st || st.backendDown) { this.emit("status", st); return; }
      this.status = st;
      this.mode = st.mode;
      var src = st.data_source || {};
      this.sourceKind = src.kind || this.sourceKind;
      this.sourceFile = src.file || null;
      this.emit("status", st);
    },

    setConfig: function (cfg) { this.config = cfg; this.emit("config", cfg); },

    // Same rule as backend/app/events.py, used only for the in-browser demo
    _derive: function (r) {
      var ev = this._open;
      if (r.alarm === 1) {
        if (!ev) {
          ev = { id: this._nextId++, open: true, mode: "demo", demo: true, start_ts: r.t / 1000, end_ts: null,
                 last_ts: r.t / 1000, start_n: r.pair, end_n: r.pair, pairs: 0, flagged: 0, max_votes: 0,
                 min_fq: null, fq_unknown: 0, closed_by: null };
          this.events.push(ev); this._open = ev;
        }
        ev.pairs++; ev.flagged += r.flag; ev.last_ts = r.t / 1000; ev.end_n = r.pair;
        ev.max_votes = Math.max(ev.max_votes, r.votes);
        if (r.fq === null || r.fq === undefined) ev.fq_unknown++;
        else if (ev.min_fq === null || r.fq < ev.min_fq) ev.min_fq = r.fq;
        this.emit("events");
      } else if (ev) {
        ev.open = false; ev.end_ts = r.t / 1000; ev.closed_by = "alarm cleared";
        this._open = null;
        this.emit("events");
      }
    },

    sourceLabel: function () {
      if (this.mode === "live") return "TRỰC TIẾP · UART FPGA";
      if (this.sourceKind === "replay") return "DEMO · phát lại" + (this.sourceFile ? " " + this.sourceFile : "");
      if (this.sourceKind === "browser") return "DEMO · giả lập trong trình duyệt";
      return "DEMO · giả lập";
    }
  };

  // Display preferences (kept in this browser only)
  var PREF_KEY = "fpga-dash-prefs";
  var defaults = { chartWindowS: 30, eventRows: 40, animateCamera: true, swapUV: false, camAdjust: null };
  var prefs = Object.assign({}, defaults);
  try { Object.assign(prefs, JSON.parse(localStorage.getItem(PREF_KEY) || "{}")); } catch (e) { /* storage unavailable */ }
  Store.prefs = prefs;
  Store.prefDefaults = defaults;
  Store.savePrefs = function (p) {
    Object.assign(prefs, p);
    try { localStorage.setItem(PREF_KEY, JSON.stringify(prefs)); } catch (e) { /* storage unavailable */ }
    Store.emit("prefs", prefs);
  };

  window.Store = Store;
})();
