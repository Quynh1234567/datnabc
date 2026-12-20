(function () {
  "use strict";

  var $ = function (id) { return document.getElementById(id); };
  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ---- Clock ----
  function pad(n, w) { n = String(n); while (n.length < (w || 2)) n = "0" + n; return n; }
  function hms(d) { return pad(d.getHours()) + ":" + pad(d.getMinutes()) + ":" + pad(d.getSeconds()); }
  function tickClock() {
    var d = new Date();
    $("clockTime").textContent = hms(d);
    $("clockDate").textContent = d.toLocaleDateString("vi-VN", { weekday: "short", day: "2-digit", month: "short", year: "numeric" });
  }
  tickClock();
  setInterval(tickClock, 1000);

  // ---- Components ----
  var chart = new ScoreChart($("scoreChart"), { windowMs: Store.prefs.chartWindowS * 1000, thr: Demo.THR_Q });
  var cam = new CameraView($("cameraCanvas"));
  cam.draw();
  var liveCam = new CameraLive($("camLive"));
  window.LiveCam = liveCam;                 // used by camera-tools.js
  var lastCamFrameAt = 0, espStatus = null;

  var source = null;          // Demo.Source (in-browser) or BackendSource
  var viaBackend = false;
  var mode = "demo";          // "demo" | "live" (as reported by the backend)
  var events = 0, lastAlarm = 0, lastRowAt = 0, maxRows = Store.prefs.eventRows, firstRow = true;
  var arrivals = [];          // record times, LIVE result-rate display
  var body = $("eventsBody");

  function fmtScore(v) { return (v >= 0 ? "+" : "−") + UI.fix(Math.abs(v), 3); }
  function scoreCell(rec) {
    if (rec.fq === null || rec.fq === undefined) {
      var why = rec.fqStatus === "wrapped"
        ? ["tràn", "f_q từ 2,0 trở lên: 32 bit thấp gửi trong trường F đã bị tràn. Cờ của FPGA vẫn đúng."]
        : ["lệch", "Giá trị F không khớp miền giá trị của mô hình cùng với cờ A. Kiểm tra backend có dùng đúng ocsvm_params.vh của bitstream không."];
      return '<span title="F = ' + (rec.fqHex || "?") + ". " + why[1] + '">—<span class="fq-note">' + why[0] + "</span></span>";
    }
    return fmtScore(rec.fq);
  }
  function setState(dotId, textId, cls, text) {
    $(dotId).className = "dot dot-" + cls;
    $(textId).className = "status-" + cls;
    $(textId).textContent = text;
  }

  function setDetection(rec) {
    var on = rec.alarm === 1;
    $("detText").textContent = on ? "BẤT THƯỜNG" : "BÌNH THƯỜNG";
    $("detText").className = on ? "status-danger" : "status-ok";
    $("detDot").className = "dot " + (on ? "dot-danger" : "dot-ok");
    $("cardDetection").classList.toggle("is-alarm", on);
    $("detScore").innerHTML = scoreCell(rec);
    var vs = $("videoState");
    vs.textContent = on ? "BẤT THƯỜNG" : "BÌNH THƯỜNG";
    vs.className = "video-badge badge-state " + (on ? "state-danger" : "state-ok");
  }

  function addRow(rec) {
    if (firstRow) { body.innerHTML = ""; firstRow = false; }
    var tr = document.createElement("tr");
    var anomaly = rec.alarm === 1;
    if (anomaly) tr.className = "is-anomaly";
    if (!reduceMotion) tr.classList.add("is-new");
    if (rec.raw) tr.title = rec.raw;
    tr.innerHTML =
      '<td class="mono">' + hms(new Date(rec.t)) + "</td>" +
      '<td class="mono num">' + scoreCell(rec) + "</td>" +
      '<td class="num"><span class="flag mono flag-' + rec.flag + '">' + rec.flag + "</span></td>" +
      '<td><span class="filter mono' + (anomaly ? " on" : "") + '">' + rec.votes + "/" + (rec.windowSize || 7) + "</span></td>" +
      '<td><span class="chip ' + (anomaly ? "chip-danger" : "chip-ok") + '"><span class="dot ' + (anomaly ? "dot-danger" : "dot-ok") + '" aria-hidden="true"></span>' + (anomaly ? "BẤT THƯỜNG" : "BÌNH THƯỜNG") + "</span></td>";
    body.insertBefore(tr, body.firstChild);
    while (body.children.length > maxRows) body.removeChild(body.lastChild);
  }

  function handle(rec, quiet) {
    if (!quiet || !viaBackend) Store.addRecord(rec);
    chart.push(rec);
    if (!quiet) chart.render();
    cam.setMode(rec.scene);
    setDetection(rec);
    $("pairNo").textContent = rec.pair;
    arrivals.push(rec.t);
    if (rec.alarm && !lastAlarm) { events++; $("eventCount").textContent = events; }
    if (rec.t - lastRowAt >= 1000 || rec.alarm !== lastAlarm) { addRow(rec); lastRowAt = rec.t; }
    lastAlarm = rec.alarm;
  }

  function resetView() {
    chart.clear();
    body.innerHTML = '<tr class="empty"><td colspan="5">Đang chờ kết quả đầu tiên…</td></tr>';
    firstRow = true; events = 0; lastAlarm = 0; lastRowAt = 0; arrivals = [];
    $("eventCount").textContent = "0";
    $("detScore").textContent = "—";
    $("pairNo").textContent = "0";
  }

  // ---- Mode presentation ----
  function applyMode(m, st) {
    mode = m;
    var live = m === "live";
    document.body.classList.toggle("is-live", live);
    chart.demo = !live;
    var src = st && st.data_source ? st.data_source : {};

    var pill = $("modePill");
    pill.className = "pill " + (live ? "pill-ok" : "pill-warn");
    pill.firstElementChild.className = "dot " + (live ? "dot-ok" : "dot-warn");
    pill.title = live ? "Kết quả nhận từ FPGA qua UART" : "Mọi dữ liệu trên trang là giả lập hoặc phát lại";
    $("modeText").textContent = live ? "TRỰC TIẾP · UART FPGA" : (src.kind === "replay" ? "CHẾ ĐỘ DEMO · PHÁT LẠI" : "CHẾ ĐỘ DEMO");

    $("videoDemo").hidden = live;
    $("videoEmpty").hidden = !live;
    $("camLive").hidden = true;
    liveCam.clear();
    $("camLegend").hidden = live;
    $("camTools").hidden = !live;
    if (!live) $("videoRec").hidden = true;
    if (!live && window.CameraTools) window.CameraTools.close();
    $("camPanelSub").textContent = live
      ? "Ảnh xem trước 160 × 120 do ESP32-S3 gửi lên · chỉ để xem, không tham gia phát hiện"
      : "Hình minh họa · lưới chuyển động 4 × 4 (48 đặc trưng)";
    lastCamFrameAt = 0;
    if (live) { $("videoTime").textContent = "--:--:--.---"; }
    $("eventsSub").textContent = live ? "Mỗi giây một kết quả, kèm mọi lần đổi trạng thái báo động · từ FPGA" : "Mỗi giây lấy một cặp khung · DEMO";
    $("chartSub").innerHTML = live
      ? "Điểm quyết định f<sub>q</sub> của từng cặp khung, " + Store.prefs.chartWindowS + " s gần nhất, giải mã từ trường F của UART. FPGA gắn cờ khi f<sub>q</sub> &lt; THR_Q."
      : "Điểm quyết định f<sub>q</sub> của từng cặp khung, " + Store.prefs.chartWindowS + " s gần nhất · DỮ LIỆU DEMO. Cặp bị gắn cờ khi f<sub>q</sub> &lt; THR_Q.";
    $("chartNote").textContent = live
      ? "Trường F chỉ chứa 32 bit thấp của f_q. Giá trị nào backend không giải mã chắc chắn được thì bị bỏ khỏi đường điểm và ghi “tràn” hoặc “lệch” (không khớp mô hình) trong bảng. Cờ của FPGA không bị ảnh hưởng."
      : (src.kind === "replay" ? "Phát lại từ file đã ghi. Đây không phải bo đang chạy." : "THR_Q là ngưỡng lưu trong tham số mô hình (ocsvm_params.vh). Đường điểm số là dữ liệu giả lập, không phải số đo.");
    $("footText").textContent = live
      ? "TRỰC TIẾP: kết quả phát hiện lấy từ UART của FPGA; ảnh camera lấy từ cổng ESP32-S3 (nếu đã chọn ở trang Cài đặt). Ảnh chỉ để xem, không tham gia phát hiện."
      : "Bản demo. Trạng thái, điểm số, cờ và sự kiện là giả lập hoặc phát lại cho tới khi chọn chế độ trực tiếp ở trang Cài đặt.";

    if (live) {
      setState("camDot", "camText", "muted", "CHƯA THEO DÕI");
      $("camSub").textContent = "Ảnh camera chưa được nối vào backend";
      setState("espDot", "espText", "muted", "CHƯA THEO DÕI");
      $("espSub").textContent = "Cổng ESP32-S3 chưa được nối vào backend";
      $("fpsLabel").textContent = "Tốc độ nhận kết quả";
      $("fpsUnit").textContent = "kết quả/s";
      $("fpsSub").textContent = "Đếm tại máy tính trong 5 s gần nhất";
    } else {
      setState("camDot", "camText", "ok", "ĐÃ KẾT NỐI");
      $("camSub").textContent = "OV5640 · ảnh xám 160 × 120";
      setState("espDot", "espText", "ok", "ĐÃ KẾT NỐI");
      $("espSub").textContent = "Thu ảnh · gửi sang FPGA qua SPI";
      $("fpsLabel").textContent = "Tốc độ khung hình";
      $("fpsValue").textContent = "12,5";
      $("fpsUnit").textContent = "khung/s";
      $("fpsSub").textContent = "Cấu hình danh định của camera, không phải số đo";
    }
    chart.render();
  }

  function applyStatus(st) {
    if (st.backendDown) {
      setState("fpgaDot", "fpgaText", "danger", "MẤT BACKEND");
      $("fpgaSub").textContent = "Mất kết nối tới backend, đang thử lại…";
      $("sourceDot").className = "dot dot-danger";
      $("sourceTitle").textContent = "Không kết nối được backend";
      return;
    }
    if (st.mode !== mode) applyMode(st.mode, st);
    var src = st.data_source || {};
    if (st.mode === "live") {
      if (st.receiving) {
        setState("fpgaDot", "fpgaText", "ok", "ĐÃ KẾT NỐI");
        $("fpgaSub").textContent = (src.port || "") + " · " + (src.baud || "") + " 8N1" + (st.sd ? " · " + st.sd.clock_mhz + " MHz" : "");
      } else if (src.state === "open") {
        setState("fpgaDot", "fpgaText", "warn", "KHÔNG CÓ DỮ LIỆU");
        $("fpgaSub").textContent = (src.port || "") + " đang mở nhưng 3 s qua không có kết quả";
      } else {
        setState("fpgaDot", "fpgaText", "danger", src.state === "error" ? "LỖI" : "MẤT KẾT NỐI");
        $("fpgaSub").textContent = src.last_error ? "Lỗi: " + src.last_error : ((src.port || "") + " · " + UI.state(src.state));
      }
      if (!st.receiving) {                       // never leave a stale NORMAL/ANOMALY on screen
        setState("detDot", "detText", "muted", "KHÔNG CÓ DỮ LIỆU");
        $("detScore").textContent = "—";
        $("cardDetection").classList.remove("is-alarm");
        $("videoState").textContent = "KHÔNG CÓ DỮ LIỆU";
        $("videoState").className = "video-badge badge-state state-ok";
      }
      applyEsp(st.esp || {});
      showRec(st.recorder);
      $("sourceDot").className = "dot " + (st.receiving ? "dot-ok" : "dot-danger");
      $("sourceTitle").textContent = "Nguồn dữ liệu: UART của FPGA (trực tiếp)";
      $("sourceSub").textContent = (src.port || "?") + " · dòng hợp lệ " + st.counters.lines_ok + " · bị loại " + st.counters.lines_bad +
        (st.counters.reconnects ? " · nối lại " + st.counters.reconnects : "") + " · lọc 5/7: trên FPGA" +
        (st.last_bad_lines && st.last_bad_lines.length && /missing L/.test(st.last_bad_lines[st.last_bad_lines.length - 1].error) &&
         st.server_time - st.last_bad_lines[st.last_bad_lines.length - 1].timestamp < 5   // only while such lines keep coming
          ? " · dòng thiếu L: bitstream cũ, hãy nạp bản có lọc 5/7" : "");
    } else {
      setState("fpgaDot", "fpgaText", "ok", "ĐÃ KẾT NỐI");
      $("fpgaSub").textContent = "Tang Nano 20K · GW2AR-18C";
      $("sourceDot").className = "dot dot-warn";
      $("sourceTitle").textContent = src.kind === "replay" ? "Nguồn dữ liệu: phát lại file (DEMO)" : "Nguồn dữ liệu: giả lập từ backend";
      $("sourceSub").textContent = src.kind === "replay" ? (src.file + " · không phải bo đang chạy") : "Chưa nối bo. Mọi giá trị trên trang đều là giả lập.";
    }
  }

  // ---- ESP32-S3 port: camera and ESP32 cards, empty-state text of the camera panel ----
  function applyEsp(e) {
    espStatus = e;
    if (!e.configured) {
      setState("camDot", "camText", "muted", "CHƯA THEO DÕI");
      $("camSub").textContent = "Chưa chọn cổng ESP32 ở trang Cài đặt";
      setState("espDot", "espText", "muted", "CHƯA THEO DÕI");
      $("espSub").textContent = "Chưa chọn cổng ESP32 ở trang Cài đặt";
      $("videoEmptyTitle").textContent = "Chưa có ảnh camera";
      $("videoEmptyText").textContent = "Vào trang Cài đặt, chọn cổng ESP32 (ví dụ COM5, 2000000 baud) rồi bấm Áp dụng. Kết quả phát hiện vẫn lấy từ UART của FPGA.";
      return;
    }
    var port = (e.port || "?") + " · " + (e.baud || "?") + " baud";
    var cnt = e.counters || {}, flog = e.last_flog;
    if (e.state === "open") {
      setState("espDot", "espText", flog || cnt.frames_ok ? "ok" : "warn", flog || cnt.frames_ok ? "ĐÃ KẾT NỐI" : "ĐANG KHỞI ĐỘNG");
      $("espSub").textContent = port + (flog ? " · đã gửi khung số " + flog.seq : " · chờ ESP32 khởi động (~3 s)");
    } else {
      setState("espDot", "espText", "danger", e.state === "error" ? "LỖI" : "MẤT KẾT NỐI");
      $("espSub").textContent = e.last_error ? "Lỗi: " + e.last_error : port + " · " + UI.state(e.state);
    }
    if (e.receiving_frames) {
      var lf = e.last_frame || {};
      setState("camDot", "camText", "ok", "ĐÃ KẾT NỐI");
      $("camSub").textContent = "OV5640 · " + (lf.w || "?") + " × " + (lf.h || "?") + " · " + UI.fix(liveCam.fps(), 1) + " ảnh/s" +
        (lf.age_ms !== null && lf.age_ms !== undefined ? " · trễ ESP " + lf.age_ms + " ms" : "");
    } else if (e.state === "open") {
      setState("camDot", "camText", "warn", "CHƯA CÓ ẢNH");
      $("camSub").textContent = (cnt.frames_bad ? cnt.frames_bad + " ảnh lỗi bị bỏ · " : "") + "đang chờ ảnh từ " + (e.port || "ESP32");
    } else {
      setState("camDot", "camText", "danger", "MẤT KẾT NỐI");
      $("camSub").textContent = "Không đọc được cổng " + (e.port || "ESP32");
    }
    if (!e.receiving_frames) {
      $("videoEmptyTitle").textContent = e.state === "open" ? "Đang chờ ảnh từ ESP32-S3…" : "Mất kết nối cổng ESP32-S3";
      $("videoEmptyText").textContent = e.state === "open"
        ? "Cổng " + (e.port || "") + " đã mở; ESP32 vừa được khởi động lại và cần khoảng 3 s để bật camera. Nếu chờ lâu vẫn không có ảnh, kiểm tra baud (firmware hiện tại dùng 2000000)."
        : (e.last_error ? "Lỗi: " + e.last_error : "Kiểm tra cáp USB của ESP32 và tên cổng trong trang Cài đặt.");
    }
  }

  function showRec(r) {
    var on = !!(r && r.recording && mode === "live");
    $("videoRec").hidden = !on;
    $("videoRec").title = on && r.current ? "Đang ghi video bất thường: " + UI.fix(r.current.seconds, 1) + " s" : "";
  }

  function onCamFrame(fr) {
    if (mode !== "live") return;
    liveCam.draw(fr, !!Store.prefs.swapUV);
    lastCamFrameAt = Date.now();
    $("camLive").hidden = false;
    $("videoEmpty").hidden = true;
    var t = fr.timestamp * 1000;
    $("videoTime").textContent = hms(new Date(t)) + "." + pad(new Date(t).getMilliseconds(), 3);
  }

  // camera panel falls back to the message when no image arrived for 3 s
  setInterval(function () {
    if (mode !== "live") return;
    if (Date.now() - lastCamFrameAt > 3000) {
      $("camLive").hidden = true;
      $("videoEmpty").hidden = false;
      if (lastCamFrameAt) $("videoTime").textContent = "--:--:--.---";
    }
  }, 1000);

  // LIVE result rate: results received in the last 5 s
  setInterval(function () {
    if (mode !== "live") return;
    var now = Date.now();
    arrivals = arrivals.filter(function (t) { return now - t <= 5000; });
    $("fpsValue").textContent = UI.fix(arrivals.length / 5, 1);
  }, 1000);

  // ---- Camera animation (in-browser demo only) ----
  var lastFrame = 0;
  function loop(ts) {
    if (!viaBackend || mode !== "live") {
      if (source && source.running() && Store.prefs.animateCamera && ts - lastFrame >= (reduceMotion ? 200 : 40)) {
        cam.step(); cam.draw(); lastFrame = ts;
        var d = new Date();
        $("videoTime").textContent = hms(d) + "." + pad(d.getMilliseconds(), 3);
      }
    }
    requestAnimationFrame(loop);
  }

  // ---- Pause ----
  var btn = $("btnPause");
  btn.addEventListener("click", function () {
    if (!source) return;
    
    if (source.running()) {
      source.stop();
      btn.setAttribute("aria-pressed", "true");
      $("btnPauseText").textContent = "Tiếp tục";
      btn.querySelector("svg").innerHTML = '<path d="M5 3 L13 8 L5 13 Z"/>';
    } else {
      source.start();
      btn.setAttribute("aria-pressed", "false");
      $("btnPauseText").textContent = "Tạm dừng";
      btn.querySelector("svg").innerHTML = '<rect x="4" y="3" width="3" height="10" rx="1"/><rect x="9" y="3" width="3" height="10" rx="1"/>';
    }
  });

  // ---- Choose the data source ----
  function useBrowserDemo() {
    source = new Demo.Source();
    Store.viaBackend = false;
    Store.localEvents = true;
    Store.mode = "demo"; Store.sourceKind = "browser";
    source.onPair(function (rec) { handle(rec); });
    applyMode("demo", null);
    $("sourceTitle").textContent = "Nguồn dữ liệu: giả lập trong trình duyệt";
    $("sourceSub").textContent = "Trang được mở mà không có backend. Mọi giá trị đều là giả lập.";
    window.__demoSource = source; // for debugging in the browser console
    source.start();
  }

  function checkVersion(st) {
    if (!st || !st.version || st.version === Store.version) { $("versionWarn").hidden = true; return; }
    $("versionWarn").hidden = false;
    $("versionWarn").textContent = "Trình duyệt đang dùng giao diện phiên bản " + Store.version + " nhưng backend là phiên bản " + st.version +
      ". Bấm Ctrl+F5 để tải lại. Nếu vẫn thấy dòng này, tắt mọi cửa sổ web cũ rồi chạy lại MO_WEB.bat.";
  }

  function useBackend(found) {
    viaBackend = true;
    checkVersion(found.status);
    source = found.source;
    $("btnPauseText").textContent = "Tạm dừng";
    Store.viaBackend = true;
    source.onHello(function (h) {
      resetView();
      Store.setStatus(h.status);
      if (h.config) Store.setConfig(h.config);
      Store.setHistory(h.history);
      Store.setEvents(h.events);
      applyMode(h.status.mode, h.status);
      applyStatus(h.status);
      for (var i = 0; i < h.history.length; i++) handle(h.history[i], true);
      chart.render();
    });
    source.onStatus(function (st) { Store.setStatus(st); applyStatus(st); });
    source.onEvent(function (ev) { Store.upsertEvent(ev); });
    source.onFrame(onCamFrame);
    source.onRec(function (st) { Store.emit("rec", st); showRec(st); });
    source.onReset(function (m) {
      resetView();
      Store.reset();
      Store.setStatus(m.status);
      applyMode(m.mode, m.status);
      fetch("api/config", { cache: "no-store" }).then(function (r) { return r.json(); }).then(Store.setConfig.bind(Store)).catch(function () {});
    });
    source.onPair(function (rec) {
      if (rec.mode !== mode) applyMode(rec.mode, null);
      handle(rec);
    });
    Store.setStatus(found.status);
    applyMode(found.status.mode, found.status);
    applyStatus(found.status);
    window.__backendSource = source;
    source.start();
  }

  // Dashboard hooks used by the router and the Settings page
  window.DashboardPage = { show: function () { chart.render(); } };
  Store.on("prefs", function (p) {
    chart.windowMs = p.chartWindowS * 1000;
    var from = (Store.records.length ? Store.records[Store.records.length - 1].t : Date.now()) - chart.windowMs - 1000;
    chart.data = Store.records.filter(function (r) { return r.t >= from; });
    applyMode(mode, Store.status);
    maxRows = p.eventRows;
    while (body.children.length > maxRows) body.removeChild(body.lastChild);
    chart.render();
  });
  // nav badge: number of alarm events this session
  Store.on("events", function () {
    var b = $("navEventCount");
    b.textContent = Store.events.length;
    b.hidden = Store.events.length === 0;
  });
  Store.on("reset", function () { $("navEventCount").hidden = true; });

  BackendSource.detect(1500).then(function (found) {
    if (found) useBackend(found); else useBrowserDemo();
    requestAnimationFrame(loop);
  });
})();
