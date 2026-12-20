/* Hardware Details: design parameters (from the RTL) and the counters reported by the board over UART. */
(function () {
  "use strict";

  var root = null, visible = false, timer = null;

  function kv(rows, live) {
    return '<dl class="kv">' + rows.map(function (r) {
      return "<dt>" + UI.esc(r[0]) + '</dt><dd' + (live ? ' class="live"' : "") + ">" + r[1] + (r[2] ? '<span class="src">' + UI.esc(r[2]) + "</span>" : "") + "</dd>";
    }).join("") + "</dl>";
  }

  function liveRows() {
    var st = Store.status, last = Store.records.length ? Store.records[Store.records.length - 1] : null;
    if (!Store.viaBackend) return null;
    var src = (st && st.data_source) || {};
    var rows = [];
    rows.push(["Nguồn dữ liệu", UI.esc(Store.sourceLabel()), Store.mode === "live" ? "các giá trị bên dưới do bo gửi lên" : "không phải bo đang chạy: các giá trị bên dưới là giả lập hoặc phát lại"]);
    if (Store.mode === "live") rows.push(["Cổng nối tiếp", UI.esc((src.port || "—") + " · " + (src.baud || "—") + " 8N1 · " + UI.state(src.state)), src.last_error ? "lỗi gần nhất: " + src.last_error : ""]);
    if (st) rows.push(["Dòng UART", UI.num(st.counters.lines_ok) + " hợp lệ · " + UI.num(st.counters.lines_bad) + " bị loại", st.counters.reconnects ? st.counters.reconnects + " lần nối lại" : ""]);
    if (st && st.model) rows.push(["Hằng số mô hình đang dùng", "THR_Q " + st.model.thr_q + " (" + UI.fix(st.model.thr, 6) + ") · RHO_Q " + st.model.rho_q, "backend đọc từ: " + st.model.source]);
    if (st && st.sd) {
      rows.push(["Tự kiểm tra SDRAM", st.sd.errors === 0 ? "Tốt · đã kiểm tra " + st.sd.words + " từ" : st.sd.errors + " từ sai trên " + st.sd.words, "dòng SD lúc " + UI.hms(st.sd.timestamp * 1000)]);
      rows.push(["Xung nhịp bo báo", st.sd.clock_mhz + " MHz", "trường K của dòng SD"]);
    } else {
      rows.push(["Tự kiểm tra SDRAM", "—", "dòng SD chỉ gửi một lần sau khi reset; bấm nút reset trên bo để xem"]);
    }
    if (last) {
      rows.push(["Kết quả gần nhất", "N = " + last.pair + " · seq = " + (last.seq === undefined ? "—" : last.seq), UI.dateTime(last.t)]);
      rows.push(["Trường F", UI.esc(last.fqHex || "—") + " → " + (last.fqRaw === undefined ? "—" : last.fqRaw) + " → f_q " + UI.score(last.fq), "trạng thái giải mã: " + ({ exact: "chính xác", exact_if_below: "chính xác nếu f_q < 3,0", wrapped: "bị tràn", inconsistent: "lệch mô hình" }[last.fqStatus] || "—")]);
      rows.push(["Khối HS (C)", last.cycles ? UI.num(last.cycles) + " chu kỳ" + (last.cyclesMs ? " = " + UI.fix(last.cyclesMs, 3) + " ms" : "") : "—",
                 last.cycles && !last.cyclesMs ? "chưa biết xung nhịp: chưa nhận dòng SD và chưa đặt xung nhịp ở trang Cài đặt" : ""]);
      rows.push(["Khung → cờ (T)", last.latencyCycles ? UI.num(last.latencyCycles) + " chu kỳ" + (last.latencyMs ? " = " + UI.fix(last.latencyMs, 3) + " ms" : "") : "—", ""]);
      rows.push(["Số lần bão hòa u, v (S)", last.sat === undefined ? "—" : UI.num(last.sat), "trong 64 vòng lặp của cặp này"]);
      rows.push(["Cặp bị bỏ (D)", last.drop === undefined ? "—" : UI.num(last.drop), "bộ đếm 8 bit từ lúc reset, do khối tính đang bận"]);
      rows.push(["Khung đã nhận (R)", last.rx === undefined ? "—" : UI.num(last.rx), "bộ đếm 16 bit từ lúc reset"]);
      rows.push(["Kiểm tra Σz (Z / ZV)", last.zvPresent ? (last.zvMatch ? "có ZV, tổng khớp với Z" : "có ZV, tổng KHÔNG khớp với Z") : "dòng này không có trường ZV", ""]);
    } else {
      rows.push(["Kết quả gần nhất", "—", "chưa nhận được kết quả nào"]);
    }
    var e = st && st.esp;
    if (e && e.configured) {
      var c = e.counters || {}, lf = e.last_frame, fl = e.last_flog;
      rows.push(["Cổng ESP32-S3", UI.esc((e.port || "—") + " · " + (e.baud || "—") + " baud · " + UI.state(e.state)), e.last_error ? "lỗi gần nhất: " + e.last_error : "mở cổng sẽ khởi động lại ESP32"]);
      rows.push(["Ảnh camera nhận được", UI.num(c.frames_ok || 0) + " ảnh tốt · " + UI.num(c.frames_bad || 0) + " ảnh lỗi bị bỏ",
                 lf ? "ảnh gần nhất: số " + lf.seq + ", " + lf.w + " × " + lf.h + ", " + ({ jpeg: "JPEG", yuv420: "YUV 4:2:0", gray: "ảnh xám" }[lf.kind] || lf.kind) + ", " + UI.num(lf.bytes) + " byte" : "chưa có ảnh"]);
      if (lf) rows.push(["Độ trễ ảnh", (lf.age_ms === null || lf.age_ms === undefined ? "—" : "ESP " + lf.age_ms + " ms") + " · truyền " + UI.fix(lf.tx_ms, 0) + " ms", "age do ESP32 ghi trong dòng tiêu đề ảnh; truyền = thời gian nhận hết khối ảnh"]);
      rows.push(["Khung ESP32 gửi FPGA", fl ? "khung số " + fl.seq + " · SPI " + UI.num(fl.spi_us) + " µs" : "—", "dòng F seq=… trong log ESP32"]);
    } else if (Store.mode === "live") {
      rows.push(["Cổng ESP32-S3", "không dùng", "chọn cổng ESP32 ở trang Cài đặt để hiện ảnh camera"]);
    }
    return rows;
  }

  function renderLive() {
    if (!visible) return;
    var rows = liveRows(), host = root.querySelector("#hwLive");
    host.innerHTML = rows ? kv(rows, Store.mode === "live")
      : '<div class="empty-state"><strong>Backend chưa chạy</strong>Chạy lệnh “python run.py” rồi mở http://localhost:8000 để xem các bộ đếm của bo.</div>';
  }

  function build(el) {
    root = el;
    el.innerHTML =
      '<header class="page-head"><div><h2>Phần cứng</h2><p>Thông số thiết kế đọc từ mã RTL của bitstream hs_scene_fast, và các bộ đếm bo gửi lên trong mỗi dòng UART.</p></div>' +
      "</header>" +
      '<section class="card panel"><header class="panel-head"><div><h2>Bo gửi lên</h2><p class="panel-sub">Cập nhật mỗi giây từ các dòng UART mới nhất.</p></div></header><div id="hwLive"></div></section>' +
      '<section class="grid-2e">' + HardwareInfo.map(function (sec, i) {
        var rows = sec.rows.map(function (r) { return [r[0], UI.esc(r[1]), r[2]]; });
        return '<article class="card panel"><header class="panel-head"><div><h2>' + UI.esc(sec.title) + "</h2></div></header>" + kv(rows, false) + "</article>";
      }).join("") + "</section>" +
      '<p class="note">Chữ xám dưới mỗi giá trị là tên file nguồn. Dòng ghi “suy ra” được tính từ các tham số đó, không phải số đo. Trang không ghi số tài nguyên và công suất vì file báo cáo Gowin duy nhất hiện có thuộc bản build 54 MHz cũ.</p>';
  }

  Store.on("status", function () { if (visible) renderLive(); });

  window.HardwarePage = {
    show: function (el) {
      if (!root) build(el);
      visible = true;
      renderLive();
      clearInterval(timer);
      timer = setInterval(renderLive, 1000);
    },
    hide: function () { visible = false; clearInterval(timer); }
  };
})();
