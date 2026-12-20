/* Demo camera view drawn on a canvas.
 * A simple grayscale corridor with one or two walking figures. In the "anomaly"
 * part of the demo script a figure runs and swerves. A 4 × 4 grid (the same cell
 * layout as the 48 features: 4 × 4 cells × [u, v, |v|]) is shaded by a rough motion
 * level per cell. This is an illustration only, not output of the FPGA.
 */
(function () {
  "use strict";

  function CameraView(canvas) {
    this.c = canvas;
    this.g = canvas.getContext("2d");
    this.W = canvas.width;
    this.H = canvas.height;
    this.mode = "normal";
    this.walkers = [
      { x: 0.15, y: 0.62, vx: 0.0011, vy: 0, s: 1.0, phase: 0 },
      { x: 0.80, y: 0.74, vx: -0.0008, vy: 0, s: 1.15, phase: 1.7 }
    ];
    this.cell = new Float32Array(16);
    this.bg = this.paintBackground();
  }

  CameraView.prototype.paintBackground = function () {
    var off = document.createElement("canvas");
    off.width = this.W; off.height = this.H;
    var g = off.getContext("2d"), W = this.W, H = this.H;
    // walls / floor in perspective
    var vx = W * 0.5, vy = H * 0.36;
    g.fillStyle = "#3a3d40"; g.fillRect(0, 0, W, H);
    g.fillStyle = "#4a4d50";
    g.beginPath(); g.moveTo(0, H); g.lineTo(vx - W * 0.12, vy + H * 0.08); g.lineTo(vx + W * 0.12, vy + H * 0.08); g.lineTo(W, H); g.closePath(); g.fill();
    g.fillStyle = "#2f3134";
    g.beginPath(); g.moveTo(0, 0); g.lineTo(vx - W * 0.12, vy - H * 0.12); g.lineTo(vx - W * 0.12, vy + H * 0.08); g.lineTo(0, H); g.closePath(); g.fill();
    g.beginPath(); g.moveTo(W, 0); g.lineTo(vx + W * 0.12, vy - H * 0.12); g.lineTo(vx + W * 0.12, vy + H * 0.08); g.lineTo(W, H); g.closePath(); g.fill();
    g.fillStyle = "#56595c"; g.fillRect(vx - W * 0.12, vy - H * 0.12, W * 0.24, H * 0.2);
    // doors on the walls
    g.fillStyle = "#26282a";
    for (var i = 0; i < 3; i++) {
      var k = 0.18 + i * 0.22;
      g.fillRect(W * (0.05 + i * 0.11), H * (0.18 + i * 0.05), W * 0.05 * (1 - k * 0.6), H * (0.5 - i * 0.1));
      g.fillRect(W * (0.9 - i * 0.11), H * (0.18 + i * 0.05), W * 0.05 * (1 - k * 0.6), H * (0.5 - i * 0.1));
    }
    // floor lines
    g.strokeStyle = "rgba(255,255,255,0.06)"; g.lineWidth = 2;
    for (var j = 1; j < 7; j++) {
      var yy = vy + H * 0.08 + (H - vy - H * 0.08) * Math.pow(j / 7, 1.6);
      g.beginPath(); g.moveTo(0, yy); g.lineTo(W, yy); g.stroke();
    }
    // slight sensor noise
    var img = g.getImageData(0, 0, W, H), p = img.data;
    for (var n = 0; n < p.length; n += 4) {
      var r = (Math.random() - 0.5) * 10;
      p[n] += r; p[n + 1] += r; p[n + 2] += r;
    }
    g.putImageData(img, 0, 0);
    return off;
  };

  CameraView.prototype.setMode = function (mode) {
    if (mode === this.mode) return;
    this.mode = mode;
    var w = this.walkers[0];
    if (mode === "anomaly") { w.vx = (w.vx >= 0 ? 1 : -1) * 0.0055; w.vy = 0.002; }
    else { w.vx = (w.vx >= 0 ? 1 : -1) * 0.0011; w.vy = 0; }
  };

  CameraView.prototype.step = function () {
    var cell = this.cell;
    for (var i = 0; i < 16; i++) cell[i] *= 0.82;
    for (var k = 0; k < this.walkers.length; k++) {
      var w = this.walkers[k];
      var ox = w.x, oy = w.y;
      w.phase += Math.abs(w.vx) * 60 + 0.05;
      w.x += w.vx;
      w.y += w.vy + (this.mode === "anomaly" && k === 0 ? Math.sin(w.phase * 0.7) * 0.004 : 0);
      if (w.x < 0.05 || w.x > 0.95) w.vx = -w.vx;
      if (w.y < 0.52 || w.y > 0.86) w.vy = -w.vy;
      w.y = Math.max(0.52, Math.min(0.86, w.y));
      var speed = Math.hypot(w.x - ox, w.y - oy);
      var cx = Math.min(3, Math.floor(w.x * 4)), cy = Math.min(3, Math.floor((w.y - 0.15) * 4));
      cy = Math.max(0, cy);
      cell[cy * 4 + cx] = Math.min(1, cell[cy * 4 + cx] + speed * 90);
      if (cy > 0) cell[(cy - 1) * 4 + cx] = Math.min(1, cell[(cy - 1) * 4 + cx] + speed * 45);
    }
  };

  CameraView.prototype.drawWalker = function (g, w) {
    var W = this.W, H = this.H;
    var scale = (0.55 + (w.y - 0.5) * 1.4) * w.s;
    var hgt = H * 0.36 * scale, x = w.x * W, footY = w.y * H;
    var sw = Math.sin(w.phase) * hgt * 0.12;
    g.fillStyle = "#1c1d1f"; g.strokeStyle = "#1c1d1f"; g.lineCap = "round";
    // shadow
    g.fillStyle = "rgba(0,0,0,0.25)";
    g.beginPath(); g.ellipse(x, footY, hgt * 0.16, hgt * 0.035, 0, 0, Math.PI * 2); g.fill();
    g.fillStyle = "#1c1d1f";
    // legs
    g.lineWidth = hgt * 0.07;
    g.beginPath(); g.moveTo(x, footY - hgt * 0.45); g.lineTo(x + sw, footY); g.moveTo(x, footY - hgt * 0.45); g.lineTo(x - sw, footY); g.stroke();
    // body
    g.lineWidth = hgt * 0.14;
    g.beginPath(); g.moveTo(x, footY - hgt * 0.47); g.lineTo(x, footY - hgt * 0.8); g.stroke();
    // arms
    g.lineWidth = hgt * 0.055;
    g.beginPath(); g.moveTo(x, footY - hgt * 0.76); g.lineTo(x - sw * 0.8, footY - hgt * 0.5); g.moveTo(x, footY - hgt * 0.76); g.lineTo(x + sw * 0.8, footY - hgt * 0.5); g.stroke();
    // head
    g.beginPath(); g.arc(x, footY - hgt * 0.9, hgt * 0.075, 0, Math.PI * 2); g.fill();
  };

  CameraView.prototype.draw = function () {
    var g = this.g, W = this.W, H = this.H;
    g.drawImage(this.bg, 0, 0);
    var order = this.walkers.slice().sort(function (a, b) { return a.y - b.y; });
    for (var k = 0; k < order.length; k++) this.drawWalker(g, order[k]);

    // 4 × 4 grid overlay with per-cell motion shading
    var cw = W / 4, ch = H / 4;
    for (var i = 0; i < 16; i++) {
      var a = this.cell[i];
      if (a > 0.03) {
        g.fillStyle = "rgba(95,227,156," + (a * 0.34).toFixed(3) + ")";
        g.fillRect((i % 4) * cw, Math.floor(i / 4) * ch, cw, ch);
      }
    }
    g.strokeStyle = "rgba(95,227,156,0.45)"; g.lineWidth = 1.5;
    g.beginPath();
    for (var c = 1; c < 4; c++) { g.moveTo(c * cw, 0); g.lineTo(c * cw, H); g.moveTo(0, c * ch); g.lineTo(W, c * ch); }
    g.stroke();
  };

  window.CameraView = CameraView;
})();
