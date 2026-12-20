/* Real camera preview from the ESP32-S3 (through the backend), with display-only adjustments.
 *
 * Decoding
 *   jpeg   : decoded by the browser.
 *   yuv420 : Y w×h, U (w/2)×(h/2), V (w/2)×(h/2), full-range BT.601 – same formula as yuv420_to_bgr()
 *            in scripts/27_demo_monitor.py.
 *   gray   : w×h bytes.
 *
 * Adjustments (all at the native 160×120, then upscaled with high-quality smoothing):
 *   auto level  : stretch the 0.5..99.5 % luminance range, then a gamma that brings the mean brightness of the
 *                 frame to about 45 % (like a camera's auto exposure); smoothed over frames so it does not flicker
 *   brightness  : shift          contrast   : slope around mid-grey
 *   shadows     : gamma lift weighted towards dark tones (deep shadows recover, bright parts barely move)
 *   highlights  : pull bright tones down ("giảm chói"); clipped white cannot be recovered
 *   saturation  : mix with luminance
 *   denoise / sharpen : on luminance only (no colour fringes): L' = L + (sharpen − denoise) · (L − blur3×3(L)),
 *                       the same change is added to R, G and B
 *   flip H / V
 * Nothing here changes what the ESP32 sends to the FPGA: the detection is not affected.
 */
(function () {
  "use strict";

  var SCALE = 4;                                    // display canvas = 4 × native (640 × 480 for 160 × 120)

  var DEFAULTS = { autoLevel: false, brightness: 0, contrast: 0, shadows: 0, highlights: 0,
                   saturation: 0, sharpness: 0, denoise: 0, flipH: false, flipV: false };

  var PRESETS = {
    standard:  { label: "Mặc định" },
    dark:      { label: "Phòng tối", autoLevel: true, shadows: 0.35, contrast: 0.12, denoise: 0.4 },
    backlit:   { label: "Ngược sáng", shadows: 0.7, highlights: 0.5, contrast: 0.12, denoise: 0.2 },
    glare:     { label: "Chói đèn", highlights: 0.8, brightness: -0.05, contrast: 0.15, saturation: 0.08 },
    crisp:     { label: "Rõ nét", contrast: 0.12, saturation: 0.1, sharpness: 0.7 }
  };

  function bytes(b64) {
    var s = atob(b64), n = s.length, out = new Uint8Array(n);
    for (var i = 0; i < n; i++) out[i] = s.charCodeAt(i);
    return out;
  }
  function clamp(v) { return v < 0 ? 0 : v > 255 ? 255 : v; }
  function isDefault(a) { for (var k in DEFAULTS) if (a[k] !== DEFAULTS[k]) return false; return true; }

  function CameraLive(canvas) {
    this.c = canvas;                                // display canvas (on the page)
    this.g = canvas.getContext("2d");
    this.src = document.createElement("canvas");    // last decoded frame, untouched
    this.sg = this.src.getContext("2d", { willReadFrequently: true });
    this.work = document.createElement("canvas");   // processed frame at native size
    this.wg = this.work.getContext("2d");
    this.busy = false;
    this.has = false;
    this.times = [];
    this.adj = Object.assign({}, DEFAULTS);
    this.showOriginal = false;
    this.levels = null;                             // smoothed [lo, hi] for auto level
    this.hist = new Uint32Array(64);
    this.onRender = null;                           // callback(hist) after each render
  }

  CameraLive.DEFAULTS = DEFAULTS;
  CameraLive.PRESETS = PRESETS;

  CameraLive.prototype.setAdjust = function (a) {
    this.adj = Object.assign({}, DEFAULTS, a || {});
    if (!this.adj.autoLevel) this.levels = null;
    this.render();
  };

  CameraLive.prototype._fit = function (cv, w, h) {
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
  };

  CameraLive.prototype.draw = function (fr, swapUV) {
    var self = this, w = fr.w, h = fr.h;
    this.times.push(Date.now());
    if (fr.kind === "jpeg") {
      if (this.busy) return;                       // a decode is still running: skip, the next frame comes soon
      this.busy = true;
      var img = new Image();
      img.onload = function () {
        self._fit(self.src, img.naturalWidth, img.naturalHeight);
        self.sg.drawImage(img, 0, 0);
        self.busy = false; self.has = true;
        self.render();
      };
      img.onerror = function () { self.busy = false; };
      img.src = "data:image/jpeg;base64," + fr.data_b64;
      return;
    }
    var d = bytes(fr.data_b64);
    this._fit(this.src, w, h);
    var im = this.sg.createImageData(w, h), p = im.data, x, y, i, o;
    if (fr.kind === "gray") {
      for (i = 0, o = 0; i < w * h; i++, o += 4) { p[o] = p[o + 1] = p[o + 2] = d[i]; p[o + 3] = 255; }
    } else {
      var n = w * h, q = (w >> 1) * (h >> 1), uo = swapUV ? n + q : n, vo = swapUV ? n : n + q;
      for (y = 0; y < h; y++) {
        for (x = 0; x < w; x++) {
          var Y = d[y * w + x], ci = (y >> 1) * (w >> 1) + (x >> 1);
          var U = d[uo + ci] - 128, V = d[vo + ci] - 128;
          o = (y * w + x) * 4;
          p[o] = clamp(Y + 1.402 * V + 0.5);
          p[o + 1] = clamp(Y - 0.344136 * U - 0.714136 * V + 0.5);
          p[o + 2] = clamp(Y + 1.772 * U + 0.5);
          p[o + 3] = 255;
        }
      }
    }
    this.sg.putImageData(im, 0, 0);
    this.has = true;
    this.render();
  };

  function clamp01(v) { return v < 0 ? 0 : v > 1 ? 1 : v; }

  // draw an already decoded image (used by the clip player)
  CameraLive.prototype.drawImg = function (img) {
    this._fit(this.src, img.naturalWidth, img.naturalHeight);
    this.sg.drawImage(img, 0, 0);
    this.has = true;
    this.render();
  };

  // tone curve for one channel value v in [0,1]
  function tone(v, a, lv) {
    if (a.autoLevel && lv) v = Math.pow(clamp01((v - lv.lo) / (lv.hi - lv.lo)), lv.gamma);
    v += a.brightness;
    v = clamp01((v - 0.5) * (1 + a.contrast) + 0.5);
    if (a.shadows) v += (Math.pow(v, 1 / (1 + 2.2 * a.shadows)) - v) * (1 - v);   // e.g. s=1: 0.05 → 0.35, 0.5 → 0.6
    if (a.highlights) v -= a.highlights * 2 * v * v * (1 - v);                      // max −0.30 at v = 2/3
    return clamp01(v);
  }

  CameraLive.prototype.render = function () {
    if (!this.has) return;
    var w = this.src.width, h = this.src.height, a = this.adj;
    this._fit(this.c, w * SCALE, h * SCALE);
    var raw = this.sg.getImageData(0, 0, w, h), s = raw.data, n = w * h, i, o;

    // luminance histogram of the incoming frame (for auto level)
    var lh = new Uint32Array(256);
    for (i = 0, o = 0; i < n; i++, o += 4) lh[(s[o] * 77 + s[o + 1] * 150 + s[o + 2] * 29) >> 8]++;

    var out;
    if (this.showOriginal || isDefault(a)) {
      out = raw;
    } else {
      var lv = null;
      if (a.autoLevel) {
        var c = 0, l1 = 0, l99 = 255, t1 = n * 0.005, t99 = n * 0.995, sum = 0;
        for (i = 0; i < 256; i++) { c += lh[i]; sum += i * lh[i]; if (c <= t1) l1 = i; if (c < t99) l99 = i + 1; }
        var lo0 = l1 / 255, hi0 = Math.max(l1 + 24, l99) / 255;                     // ≥ ~10 % range: no noise blow-up
        var mean = clamp01(((sum / n) / 255 - lo0) / (hi0 - lo0));
        var gam = mean > 0.01 && mean < 0.99 ? Math.log(0.42) / Math.log(mean) : 1;
        gam = Math.min(1.5, Math.max(0.6, gam));                                   // at most about +1 stop either way
        var cur = { lo: lo0, hi: hi0, gamma: gam };
        var pv = this.levels;
        this.levels = pv ? { lo: pv.lo * 0.85 + cur.lo * 0.15, hi: pv.hi * 0.85 + cur.hi * 0.15, gamma: pv.gamma * 0.85 + cur.gamma * 0.15 } : cur;
        lv = this.levels;
      }
      var lut = new Uint8ClampedArray(256);
      for (i = 0; i < 256; i++) lut[i] = Math.round(tone(i / 255, a, lv) * 255);

      out = this.sg.createImageData(w, h);
      var d = out.data, k = a.sharpness * 1.4 - a.denoise * 0.9, x, y;
      var L = null;
      if (k) {                                       // luminance plane for the unsharp mask / denoise
        L = new Float32Array(n);
        for (i = 0, o = 0; i < n; i++, o += 4) L[i] = (s[o] * 77 + s[o + 1] * 150 + s[o + 2] * 29) / 256;
      }
      for (y = 0; y < h; y++) {
        var y0 = y > 0 ? y - 1 : 0, y1 = y < h - 1 ? y + 1 : h - 1;
        for (x = 0; x < w; x++) {
          var x0 = x > 0 ? x - 1 : 0, x1 = x < w - 1 ? x + 1 : w - 1;
          o = (y * w + x) * 4;
          var dl = 0;
          if (k) {
            var p0 = y * w + x;
            var lb = (L[y0 * w + x0] + L[y0 * w + x] + L[y0 * w + x1] + L[y * w + x0] + L[p0] + L[y * w + x1] +
                      L[y1 * w + x0] + L[y1 * w + x] + L[y1 * w + x1]) / 9;
            dl = k * (L[p0] - lb);
          }
          for (var ch = 0; ch < 3; ch++) d[o + ch] = lut[clamp(s[o + ch] + dl) | 0];
          if (a.saturation) {
            var L = (d[o] * 77 + d[o + 1] * 150 + d[o + 2] * 29) >> 8, f = 1 + a.saturation;
            d[o] = clamp(L + (d[o] - L) * f); d[o + 1] = clamp(L + (d[o + 1] - L) * f); d[o + 2] = clamp(L + (d[o + 2] - L) * f);
          }
          d[o + 3] = 255;
        }
      }
    }

    // 64-bin histogram of what is displayed
    var hs = this.hist; hs.fill(0);
    var od = out.data;
    for (i = 0, o = 0; i < n; i++, o += 4) hs[(od[o] * 77 + od[o + 1] * 150 + od[o + 2] * 29) >> 10]++;

    this._fit(this.work, w, h);
    this.wg.putImageData(out, 0, 0);
    var g = this.g;
    g.save();
    g.setTransform(a.flipH && !this.showOriginal ? -1 : 1, 0, 0, a.flipV && !this.showOriginal ? -1 : 1,
                   a.flipH && !this.showOriginal ? this.c.width : 0, a.flipV && !this.showOriginal ? this.c.height : 0);
    g.imageSmoothingEnabled = true;
    g.imageSmoothingQuality = "high";
    g.drawImage(this.work, 0, 0, this.c.width, this.c.height);
    g.restore();
    if (this.onRender) this.onRender(hs);
  };

  // PNG of the displayed picture with a caption strip (time, state, note that it is display-adjusted)
  CameraLive.prototype.snapshot = function (caption) {
    if (!this.has) return null;
    var W = this.c.width, H = this.c.height, strip = 30;
    var cv = document.createElement("canvas");
    cv.width = W; cv.height = H + strip;
    var g = cv.getContext("2d");
    g.drawImage(this.c, 0, 0);
    g.fillStyle = "#141517"; g.fillRect(0, H, W, strip);
    g.fillStyle = "#f2f2ee"; g.font = "13px 'Plus Jakarta Sans', 'Segoe UI', sans-serif"; g.textBaseline = "middle";
    g.fillText(caption, 10, H + strip / 2);
    return cv;
  };

  // preview frames per second over the last 2 s
  CameraLive.prototype.fps = function () {
    var now = Date.now();
    this.times = this.times.filter(function (t) { return now - t <= 2000; });
    return this.times.length / 2;
  };

  CameraLive.prototype.clear = function () {
    this.times = [];
    this.has = false;
    this.levels = null;
    this.g.clearRect(0, 0, this.c.width, this.c.height);
  };

  window.CameraLive = CameraLive;
})();
