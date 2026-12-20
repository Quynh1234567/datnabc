/* Camera toolbar: display adjustments, compare with the original, snapshot, fullscreen.
 * Settings are kept in this browser (Store.prefs.camAdjust). Display only: the detection is not affected.
 */
(function () {
  "use strict";

  var cam = window.LiveCam;
  var $ = function (id) { return document.getElementById(id); };
  var panel = $("camAdjPanel"), btn = $("camAdjBtn");
  var D = CameraLive.DEFAULTS, P = CameraLive.PRESETS;

  // slider value (integer on screen) ↔ parameter value
  var SCALE = { brightness: 1 / 200, contrast: 1 / 100, highlights: 1 / 100, shadows: 1 / 100,
                saturation: 1 / 100, sharpness: 1 / 100, denoise: 1 / 100 };

  var adj = Object.assign({}, D, Store.prefs.camAdjust || {});

  function save() { Store.savePrefs({ camAdjust: adj }); }

  function same(a, b) {
    for (var k in D) if (Math.abs((a[k] === true ? 1 : a[k] || 0) - (b[k] === true ? 1 : b[k] || 0)) > 1e-9) return false;
    return true;
  }
  function presetValues(key) { var v = Object.assign({}, D); for (var k in P[key]) if (k in D) v[k] = P[key][k]; return v; }

  function syncControls() {
    panel.querySelectorAll("[data-adj]").forEach(function (el) {
      var k = el.getAttribute("data-adj");
      if (el.type === "checkbox") el.checked = !!adj[k];
      else el.value = Math.round(adj[k] / SCALE[k]);
    });
    panel.querySelectorAll("[data-out]").forEach(function (el) {
      var k = el.getAttribute("data-out"), v = Math.round(adj[k] / SCALE[k]);
      el.textContent = v > 0 ? "+" + v : String(v);
    });
    var active = null;
    for (var key in P) if (same(adj, presetValues(key))) { active = key; break; }
    panel.querySelectorAll("[data-preset]").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.getAttribute("data-preset") === active));
    });
    var changed = !same(adj, D);
    $("videoAdjTag").hidden = !changed;
    btn.classList.toggle("is-changed", changed);
  }

  function apply() { cam.setAdjust(adj); syncControls(); save(); }

  // presets
  $("camPresets").innerHTML = Object.keys(P).map(function (k) {
    return '<button type="button" class="preset" data-preset="' + k + '" aria-pressed="false">' + UI.esc(P[k].label) + "</button>";
  }).join("");
  $("camPresets").addEventListener("click", function (e) {
    var b = e.target.closest("[data-preset]");
    if (!b) return;
    adj = presetValues(b.getAttribute("data-preset"));
    apply();
  });

  // sliders and switches
  panel.addEventListener("input", function (e) {
    var k = e.target.getAttribute("data-adj");
    if (!k) return;
    adj[k] = e.target.type === "checkbox" ? e.target.checked : Number(e.target.value) * SCALE[k];
    apply();
  });
  // double-click a slider to reset just that one
  panel.querySelectorAll('input[type="range"]').forEach(function (r) {
    r.addEventListener("dblclick", function () { adj[r.getAttribute("data-adj")] = 0; apply(); });
  });

  $("camReset").addEventListener("click", function () { adj = Object.assign({}, D); apply(); });

  // hold to compare with the original
  var cmp = $("camCompare");
  function hold(on) { cam.showOriginal = on; cmp.classList.toggle("is-held", on); cam.render(); }
  cmp.addEventListener("mousedown", function () { hold(true); });
  cmp.addEventListener("touchstart", function (e) { e.preventDefault(); hold(true); }, { passive: false });
  ["mouseup", "mouseleave", "touchend", "touchcancel", "blur"].forEach(function (ev) { cmp.addEventListener(ev, function () { if (cam.showOriginal) hold(false); }); });
  cmp.addEventListener("keydown", function (e) { if ((e.key === " " || e.key === "Enter") && !e.repeat) { e.preventDefault(); hold(true); } });
  cmp.addEventListener("keyup", function (e) { if (e.key === " " || e.key === "Enter") hold(false); });

  // open / close the panel
  function setOpen(open) {
    panel.hidden = !open;
    btn.setAttribute("aria-expanded", String(open));
    btn.classList.toggle("is-on", open);
    if (open) cam.render();
  }
  btn.addEventListener("click", function () { setOpen(panel.hidden); });

  // histogram of the displayed picture
  var hc = $("camHist"), hg = hc.getContext("2d");
  cam.onRender = function (hs) {
    if (panel.hidden) return;
    var W = hc.width, H = hc.height, max = 1, i, total = 0, dark = 0, bright = 0;
    for (i = 0; i < 64; i++) { if (hs[i] > max) max = hs[i]; total += hs[i]; if (i < 6) dark += hs[i]; if (i > 58) bright += hs[i]; }
    hg.clearRect(0, 0, W, H);
    hg.fillStyle = "rgba(95,227,156,0.9)";
    for (i = 0; i < 64; i++) {
      var bh = Math.max(hs[i] ? 1 : 0, Math.round(Math.sqrt(hs[i] / max) * (H - 2)));   // sqrt: small bins stay visible
      hg.fillRect(i * 4, H - bh, 3, bh);
    }
    var note;
    if (!total) note = "Chưa có ảnh.";
    else if (dark / total > 0.25) note = "Nhiều vùng gần như đen: thử “Làm sáng vùng tối” hoặc “Tự cân sáng”.";
    else if (bright / total > 0.15) note = "Nhiều vùng cháy sáng: thử “Giảm chói”.";
    else note = "Độ sáng phân bố ổn.";
    $("camHistNote").textContent = note;
  };

  // snapshot
  $("camSnapBtn").addEventListener("click", function () {
    var stateTxt = $("videoState").textContent;
    var now = new Date(), p = UI.pad;
    var stamp = now.getFullYear() + "-" + p(now.getMonth() + 1) + "-" + p(now.getDate()) + " " + UI.hms(now.getTime());
    var cv = cam.snapshot("Camera ESP32-S3 · " + stamp + " · kết luận: " + stateTxt + (same(adj, D) ? "" : " · ảnh đã chỉnh hiển thị"));
    if (!cv) { UI.tip(null); alertNoImage(); return; }
    cv.toBlob(function (blob) {
      var a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "camera_" + stamp.replace(/[-: ]/g, "").replace(/^(\d{8})/, "$1_") + ".png";
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
    }, "image/png");
  });
  function alertNoImage() {
    var t = $("videoEmptyTitle");
    t.textContent = "Chưa có ảnh để chụp";
  }

  // fullscreen of the video box
  var video = document.querySelector(".video");
  $("camFullBtn").addEventListener("click", function () {
    if (document.fullscreenElement) document.exitFullscreen();
    else if (video.requestFullscreen) video.requestFullscreen();
  });
  document.addEventListener("fullscreenchange", function () {
    $("camFullText").textContent = document.fullscreenElement ? "Thoát toàn màn hình" : "Toàn màn hình";
  });

  // enable/disable buttons that need a picture
  setInterval(function () { $("camSnapBtn").disabled = !cam.has; }, 500);

  cam.setAdjust(adj);
  syncControls();

  window.CameraTools = { close: function () { setOpen(false); if (document.fullscreenElement) document.exitFullscreen(); } };
})();
