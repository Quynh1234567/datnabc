/* Player for recorded alarm clips.
 * Frames come from /api/recordings/<id>/frame/<i> (the JPEGs stored in the AVI) and are shown with the real
 * time between frames. The timeline shows when the 5/7 alarm was on, from the FPGA results saved with the clip.
 * Display adjustments of the camera panel can be applied (display only).
 */
(function () {
  "use strict";

  var $ = function (id) { return document.getElementById(id); };
  var dlg = $("clipPlayer");
  var view = new CameraLive($("clipCanvas"));
  var meta = null, imgs = [], idx = 0, playing = false, timer = null, recs = [];

  function url(i) { return "api/recordings/" + encodeURIComponent(meta.id) + "/frame/" + i; }

  function load(i) {
    if (imgs[i]) return imgs[i];
    var im = new Image();
    im.decoding = "async";
    im.src = url(i);
    imgs[i] = im;
    return im;
  }
  function preload(from) { for (var k = from; k < Math.min(meta.frames, from + 25); k++) load(k); }

  // FPGA result closest in time to frame i
  function recAt(t) {
    var best = null, bd = 1e9;
    for (var k = 0; k < recs.length; k++) { var d = Math.abs(recs[k].t - t); if (d < bd) { bd = d; best = recs[k]; } }
    return bd <= 0.5 ? best : null;
  }

  function show(i) {
    if (!meta) return;
    idx = Math.max(0, Math.min(meta.frames - 1, i));
    var im = load(idx), t = meta.frame_times[idx];
    var paint = function () { view.setAdjust($("clipAdj").checked ? (Store.prefs.camAdjust || {}) : {}); view.drawImg(im); };
    if (im.complete && im.naturalWidth) paint(); else im.onload = function () { if (meta && idx === i) paint(); };
    preload(idx + 1);
    $("clipSeek").value = idx;
    var d = new Date(t * 1000);
    $("clipClock").textContent = UI.hms(t * 1000) + "." + UI.pad(d.getMilliseconds(), 3);
    $("clipPos").textContent = UI.fix(t - meta.start_ts, 1) + " / " + UI.fix(meta.duration_s, 1) + " s";
    var r = recAt(t), st = $("clipState");
    if (r) {
      st.textContent = r.alarm ? "BẤT THƯỜNG" : "BÌNH THƯỜNG";
      st.className = "video-badge badge-state " + (r.alarm ? "state-danger" : "state-ok");
      $("clipFq").textContent = "f_q " + UI.score(r.fq) + " · cờ " + r.flag + " · " + r.votes + "/7";
    } else {
      st.textContent = "—"; st.className = "video-badge badge-state state-ok"; $("clipFq").textContent = "";
    }
  }

  function step() {
    if (!playing) return;
    if (idx >= meta.frames - 1) { pause(); return; }
    var dt = (meta.frame_times[idx + 1] - meta.frame_times[idx]) * 1000 / Number($("clipSpeed").value);
    timer = setTimeout(function () { show(idx + 1); step(); }, Math.max(10, Math.min(dt, 1000)));
  }
  function play() {
    if (!meta) return;
    if (idx >= meta.frames - 1) show(0);
    playing = true; $("clipPlay").textContent = "Tạm dừng"; step();
  }
  function pause() { playing = false; clearTimeout(timer); $("clipPlay").textContent = "Phát"; }

  function drawTrack() {
    var tr = $("clipTrack"), span = meta.end_ts - meta.start_ts || 1, html = "", on = null;
    for (var k = 0; k <= recs.length; k++) {
      var r = recs[k];
      if (r && r.alarm && on === null) on = r.t;
      if (on !== null && (!r || !r.alarm)) {
        var a = Math.max(0, (on - meta.start_ts) / span), b = Math.min(1, ((r ? r.t : meta.end_ts) - meta.start_ts) / span);
        html += '<span class="band" style="left:' + (a * 100).toFixed(2) + "%;width:" + Math.max(0.3, (b - a) * 100).toFixed(2) + '%"></span>';
        on = null;
      }
    }
    var m = (meta.alarm_ts - meta.start_ts) / span;
    html += '<span class="mark" style="left:' + (m * 100).toFixed(2) + '%" title="lúc bắt đầu báo động"></span>';
    tr.innerHTML = html;
  }

  function open(cid) {
    pause();
    fetch("api/recordings/" + encodeURIComponent(cid), { cache: "no-store" }).then(function (r) {
      if (!r.ok) throw new Error("not found");
      return r.json();
    }).then(function (m) {
      meta = m; imgs = []; recs = m.records || [];
      $("clipTitle").textContent = "Video bất thường · " + UI.dateTime(m.alarm_ts * 1000).slice(0, 19);
      $("clipSub").textContent = UI.fix(m.duration_s, 1) + " s · " + m.frames + " khung · " + m.width + " × " + m.height +
        " · " + UI.fix(m.bytes / 1e6, 2) + " MB · bắt đầu " + UI.fix(m.alarm_ts - m.start_ts, 1) + " s trước khi báo động";
      $("clipSeek").max = m.frames - 1;
      $("clipDownload").href = "api/recordings/" + encodeURIComponent(m.id) + "/clip.avi";
      drawTrack();
      if (!dlg.open) dlg.showModal();
      show(m.thumb_index || 0);
    }).catch(function () { alert("Không mở được video này (có thể đã bị xóa)."); });
  }

  function close() { pause(); if (dlg.open) dlg.close(); meta = null; imgs = []; }

  $("clipPlay").addEventListener("click", function () { if (playing) pause(); else play(); });
  $("clipPrev").addEventListener("click", function () { pause(); show(idx - 1); });
  $("clipNext").addEventListener("click", function () { pause(); show(idx + 1); });
  $("clipSeek").addEventListener("input", function () { pause(); show(Number($("clipSeek").value)); });
  $("clipAdj").addEventListener("change", function () { show(idx); });
  $("clipClose").addEventListener("click", close);
  dlg.addEventListener("close", function () { pause(); meta = null; imgs = []; });
  dlg.addEventListener("click", function (e) { if (e.target === dlg) close(); });       // click on the backdrop
  dlg.addEventListener("keydown", function (e) {
    if (e.target.tagName === "SELECT") return;
    if (e.key === " ") { e.preventDefault(); if (playing) pause(); else play(); }
    else if (e.key === "ArrowLeft" && e.target.id !== "clipSeek") { pause(); show(idx - 1); }
    else if (e.key === "ArrowRight" && e.target.id !== "clipSeek") { pause(); show(idx + 1); }
  });

  window.ClipPlayer = { open: open, close: close };
})();
