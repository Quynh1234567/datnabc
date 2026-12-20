/* Event History: alarm events (periods when the FPGA 5/7 alarm is on) and the result log. */
(function () {
  "use strict";

  var root = null, filter = "all", logFilter = "all", openId = null, visible = false, timer = null;
  var clips = [], clipStatus = null, clipUsage = 0, clipsLoaded = false, clipTimer = null;

  // ---------------------------------------------------------------- recorded clips
  function clipForEvent(e) {
    var ses = Store.status ? String(Store.status.session_started) : null;
    for (var i = 0; i < clips.length; i++) {
      var c = clips[i];
      if (c.session === ses && (c.event_ids || []).indexOf(e.id) >= 0) return c;
    }
    return null;
  }

  function fetchClips() {
    if (!Store.viaBackend) { clipsLoaded = true; renderClips(); return; }
    fetch("api/recordings", { cache: "no-store" }).then(function (r) { return r.json(); }).then(function (d) {
      clips = d.clips; clipStatus = d.status; clipUsage = d.usage_bytes; clipsLoaded = true;
      renderClips(); renderEvents();
    }).catch(function () {});
  }

  var CLOSED = { "alarm ended": "hết báo động", "maximum length reached": "đạt độ dài tối đa", "camera stopped": "camera ngừng gửi ảnh",
                 "data source stopped": "đổi nguồn dữ liệu", "recording disabled": "tắt tự ghi", "frame size changed": "đổi kích thước ảnh" };

  function renderClips() {
    if (!visible) return;
    var grid = root.querySelector("#clipGrid"), sum = root.querySelector("#clipSummary");
    if (!Store.viaBackend) {
      sum.textContent = "";
      grid.innerHTML = '<div class="empty-state"><strong>Cần chạy backend</strong>Video được ghi bởi backend. Mở web bằng MO_WEB.bat.</div>';
      return;
    }
    var st = clipStatus || (Store.status && Store.status.recorder) || {}, cfg = st.settings || {};
    var esp = Store.status && Store.status.esp;
    var why = !cfg.enabled ? "Tự ghi đang TẮT (bật ở trang Cài đặt)."
      : Store.mode !== "live" ? "Chỉ ghi ở chế độ trực tiếp."
      : !(esp && esp.configured) ? "Chưa chọn cổng ESP32 nên không có ảnh để ghi."
      : "Đang bật: ghi " + UI.fix(cfg.pre_s, 0) + " s trước và " + UI.fix(cfg.post_s, 0) + " s sau mỗi lần báo động.";
    sum.textContent = clips.length + " video · " + UI.fix(clipUsage / 1e6, 1) + " / " + UI.fix(cfg.max_total_mb || 0, 0) + " MB · " + why;
    var rec = st.recording && st.current
      ? '<article class="clip clip-live"><div class="clip-thumb"><span class="badge-rec"><span class="rec-dot" aria-hidden="true"></span>ĐANG GHI</span></div>' +
        '<div class="clip-body"><strong>Đang ghi</strong><span>' + UI.fix(st.current.seconds, 1) + " s · " + st.current.frames + " khung" +
        (st.current.ending ? " · đã hết báo động, đang ghi thêm vài giây" : "") + "</span></div></article>"
      : "";
    if (!clips.length && !rec) {
      grid.innerHTML = '<div class="empty-state"><strong>Chưa có video nào</strong>' + UI.esc(why) + "</div>";
      return;
    }
    grid.innerHTML = rec + clips.map(function (c) {
      return '<article class="clip">' +
        '<button class="clip-thumb" type="button" data-play="' + UI.esc(c.id) + '" aria-label="Xem video ' + UI.esc(c.id) + '">' +
        '<img loading="lazy" alt="" src="api/recordings/' + encodeURIComponent(c.id) + "/frame/" + (c.thumb_index || 0) + '">' +
        '<span class="clip-dur mono">' + UI.fix(c.duration_s, 1) + ' s</span><span class="clip-play" aria-hidden="true">▶</span></button>' +
        '<div class="clip-body"><strong class="mono">' + UI.dateTime(c.alarm_ts * 1000).slice(0, 19) + "</strong>" +
        "<span>" + c.frames + " khung · " + UI.fix(c.bytes / 1e6, 2) + " MB · kết thúc: " + UI.esc(CLOSED[c.closed_by] || c.closed_by) + "</span>" +
        '<div class="clip-actions"><button class="tool-btn" type="button" data-play="' + UI.esc(c.id) + '">Xem</button>' +
        '<a class="tool-btn" href="api/recordings/' + encodeURIComponent(c.id) + '/clip.avi" download>Tải AVI</a>' +
        '<button class="tool-btn" type="button" data-del="' + UI.esc(c.id) + '">Xóa</button></div></div></article>';
    }).join("");
  }

  function evStatus(e) {
    if (e.open) return ['<span class="chip chip-danger"><span class="dot dot-danger" aria-hidden="true"></span>ĐANG DIỄN RA</span>', "ongoing"];
    if (e.closed_by === "stream interrupted") return ['<span class="chip chip-warn">BỊ NGẮT</span>', "interrupted"];
    return ['<span class="chip chip-muted">ĐÃ KẾT THÚC</span>', "closed"];
  }
  function duration(e) { return ((e.end_ts || (e.open ? Date.now() / 1000 : e.last_ts)) - e.start_ts); }

  function recordsOf(e) {
    var t0 = e.start_ts * 1000 - 1, t1 = (e.end_ts || e.last_ts) * 1000 + 1;
    return Store.records.filter(function (r) { return r.t >= t0 && r.t <= t1; });
  }

  function detailHtml(e) {
    var rs = recordsOf(e);
    if (!rs.length) return '<div class="note">Các kết quả của sự kiện này không còn trong bộ nhớ trình duyệt (trang chỉ giữ 20 000 kết quả gần nhất).</div>';
    var rows = rs.slice(0, 200).map(function (r) {
      return "<tr><td class=\"mono\">" + UI.hms(r.t) + '</td><td class="mono num">' + r.pair + '</td><td class="mono num">' + UI.score(r.fq) +
        '</td><td class="mono num">' + r.flag + '</td><td class="mono num">' + r.votes + "/" + (r.windowSize || 7) + '</td><td class="raw">' + UI.esc(r.raw || "(giả lập trong trình duyệt: không có dòng UART)") + "</td></tr>";
    }).join("");
    return '<div class="wrap-scroll" style="max-height:320px"><table class="data-table"><thead><tr><th>Thời gian</th><th class="num">N</th><th class="num">f<sub>q</sub></th><th class="num">A</th><th class="num">5/7</th><th class="col-raw">Dòng UART nhận được</th></tr></thead><tbody>' +
      rows + "</tbody></table></div>" + (rs.length > 200 ? '<p class="note">Hiện 200 trên tổng số ' + rs.length + " kết quả.</p>" : "");
  }

  function renderEvents() {
    var list = Store.events.slice().reverse().filter(function (e) {
      var st = evStatus(e)[1];
      return filter === "all" || (filter === "ongoing" && st === "ongoing") || (filter === "closed" && st !== "ongoing");
    });
    var tb = root.querySelector("#evBody");
    if (!list.length) {
      tb.innerHTML = '<tr><td colspan="10"><div class="empty-state"><strong>Chưa có sự kiện báo động nào</strong>' +
        "Một sự kiện bắt đầu khi có ít nhất 5 trong 7 cờ FPGA gần nhất bằng 1, và kết thúc khi điều đó không còn đúng.</div></td></tr>";
    } else {
      tb.innerHTML = list.map(function (e) {
        var st = evStatus(e), isOpen = openId === e.id;
        return '<tr class="clickable' + (e.open ? " is-open" : "") + '" data-id="' + e.id + '" tabindex="0" aria-expanded="' + isOpen + '">' +
          '<td class="mono num"><button class="expander" tabindex="-1" aria-hidden="true">' + (isOpen ? "▾" : "▸") + "</button>" + e.id + "</td>" +
          '<td class="mono">' + UI.dateTime(e.start_ts * 1000) + "</td>" +
          '<td class="mono">' + (e.end_ts ? UI.hms(e.end_ts * 1000) : "—") + "</td>" +
          '<td class="mono num">' + UI.dur(duration(e)) + "</td>" +
          '<td class="mono num">' + e.pairs + "</td>" +
          '<td class="mono num">' + e.flagged + "</td>" +
          '<td class="mono num">' + e.max_votes + "/7</td>" +
          '<td class="mono num">' + UI.score(e.min_fq) + (e.fq_unknown ? ' <span class="fq-note" title="số kết quả không giải mã được f_q">+' + e.fq_unknown + " ?</span>" : "") + "</td>" +
          '<td>' + (function () { var c = clipForEvent(e); return c ? '<button class="tool-btn btn-mini" type="button" data-play="' + UI.esc(c.id) + '">▶ Xem</button>' : '<span class="chip-muted">—</span>'; })() + "</td>" +
          "<td>" + st[0] + "</td></tr>" +
          (isOpen ? '<tr class="detail"><td colspan="10">' + detailHtml(e) + "</td></tr>" : "");
      }).join("");
    }
    var total = Store.events.length, ongoing = Store.events.filter(function (e) { return e.open; }).length;
    var tAlarm = Store.events.reduce(function (a, e) { return a + duration(e); }, 0);
    root.querySelector("#evSummary").textContent = total + " sự kiện · " + ongoing + " đang diễn ra · tổng thời gian báo động " + UI.dur(tAlarm);
  }

  function renderLog() {
    var rs = Store.records, out = [];
    for (var i = rs.length - 1; i >= 0 && out.length < 200; i--) {
      var r = rs[i];
      if (logFilter === "flag" && !r.flag) continue;
      if (logFilter === "alarm" && !r.alarm) continue;
      if (logFilter === "fq" && r.fq !== null && r.fq !== undefined) continue;
      out.push(r);
    }
    var tb = root.querySelector("#logBody");
    if (!out.length) { tb.innerHTML = '<tr><td colspan="8"><div class="empty-state"><strong>Không có kết quả nào khớp bộ lọc</strong></div></td></tr>'; return; }
    tb.innerHTML = out.map(function (r) {
      var st = r.fqStatus === "exact" || r.fqStatus === "exact_if_below" ? "" : ' <span class="fq-note">' + (r.fqStatus === "wrapped" ? "tràn" : r.fqStatus === "inconsistent" ? "lệch" : UI.esc(r.fqStatus)) + "</span>";
      return "<tr" + (r.alarm ? ' class="is-open"' : "") + '><td class="mono">' + UI.hms(r.t) + '</td><td class="mono num">' + r.pair + '</td><td class="mono num">' +
        UI.score(r.fq) + st + '</td><td class="mono num">' + r.flag + '</td><td class="mono num">' + r.votes + "/" + (r.windowSize || 7) +
        "</td><td>" + (r.alarm ? '<span class="chip chip-danger">BẤT THƯỜNG</span>' : '<span class="chip chip-ok">BÌNH THƯỜNG</span>') +
        '</td><td class="mono num">' + (r.drop === undefined ? "—" : r.drop) + '</td><td class="raw">' + UI.esc(r.raw || "(giả lập trong trình duyệt: không có dòng UART)") + "</td></tr>";
    }).join("");
  }

  function exportCsv() {
    var rows = Store.events.map(function (e) {
      return [e.id, e.mode, e.demo ? "yes" : "no", UI.dateTime(e.start_ts * 1000), e.end_ts ? UI.dateTime(e.end_ts * 1000) : "",
              duration(e).toFixed(3), e.pairs, e.flagged, e.max_votes, e.min_fq === null ? "" : e.min_fq.toFixed(6), e.fq_unknown,
              e.start_n, e.end_n, evStatus(e)[1]];
    });
    UI.downloadCsv("alarm_events_" + Store.mode + "_" + Date.now() + ".csv",
      ["id", "mode", "demo", "start", "end", "duration_s", "pairs", "fpga_flags", "max_votes", "min_fq", "fq_unknown", "start_n", "end_n", "status"], rows);
  }

  function exportLog() {
    var rows = Store.records.map(function (r) {
      return [UI.dateTime(r.t), r.pair, r.seq, r.fqHex || "", r.fqRaw === undefined ? "" : r.fqRaw, r.fq === null || r.fq === undefined ? "" : r.fq,
              r.fqStatus, r.flag, r.votes, r.windowSize || "", r.alarm, r.cycles === undefined ? "" : r.cycles, r.drop === undefined ? "" : r.drop,
              r.rx === undefined ? "" : r.rx, r.raw || ""];
    });
    UI.downloadCsv("results_" + Store.mode + "_" + Date.now() + ".csv",
      ["time", "n", "seq", "fq_hex", "fq_raw_signed", "fq", "fq_status", "flag", "votes", "window_size", "alarm", "cycles", "drop", "rx", "raw_line"], rows);
  }

  function build(el) {
    root = el;
    el.innerHTML =
      '<header class="page-head"><div><h2>Lịch sử sự kiện</h2>' +
      "<p>Một sự kiện báo động là khoảng thời gian cảnh báo 5/7 do FPGA gửi lên (trường L) đang bật. Thời gian là lúc máy tính nhận được kết quả.</p></div>" +
      "</header>" +
      '<section class="card panel"><header class="panel-head"><div><h2>Video tự ghi khi bất thường</h2><p class="panel-sub" id="clipSummary"></p></div>' +
      '<div class="toolbar"><a class="btn" href="#/settings">Cài đặt tự ghi</a></div></header><div class="clips" id="clipGrid"></div></section>' +
      '<section class="card panel"><header class="panel-head"><div><h2>Các sự kiện báo động</h2><p class="panel-sub" id="evSummary"></p></div>' +
      '<div class="toolbar"><div class="seg" role="group" aria-label="Lọc sự kiện">' +
      '<button type="button" data-f="all" aria-pressed="true">Tất cả</button><button type="button" data-f="ongoing" aria-pressed="false">Đang diễn ra</button><button type="button" data-f="closed" aria-pressed="false">Đã kết thúc</button></div>' +
      '<button class="btn" type="button" id="evExport">Xuất sự kiện ra CSV</button></div></header>' +
      '<div class="wrap-scroll" style="max-height:520px"><table class="data-table"><thead><tr><th class="num">#</th><th>Bắt đầu</th><th>Kết thúc</th><th class="num">Kéo dài</th>' +
      '<th class="num">Số cặp</th><th class="num">Cờ FPGA</th><th class="num">Phiếu cao nhất</th><th class="num">f<sub>q</sub> thấp nhất</th><th>Video</th><th>Trạng thái</th></tr></thead>' +
      '<tbody id="evBody"></tbody></table></div><p class="note">Bấm vào một dòng để xem các kết quả và dòng UART gốc của sự kiện đó.</p></section>' +
      '<section class="card panel"><header class="panel-head"><div><h2>Nhật ký kết quả</h2><p class="panel-sub">200 kết quả mới nhất khớp bộ lọc, mới nhất ở trên.</p></div>' +
      '<div class="toolbar"><div class="seg" role="group" aria-label="Lọc kết quả">' +
      '<button type="button" data-l="all" aria-pressed="true">Tất cả</button><button type="button" data-l="flag" aria-pressed="false">Cờ FPGA = 1</button>' +
      '<button type="button" data-l="alarm" aria-pressed="false">Đang báo động</button><button type="button" data-l="fq" aria-pressed="false">Không giải mã được f<sub>q</sub></button></div>' +
      '<button class="btn" type="button" id="logExport">Xuất kết quả ra CSV</button></div></header>' +
      '<div class="wrap-scroll" style="max-height:520px"><table class="data-table"><thead><tr><th>Thời gian</th><th class="num">N</th><th class="num">f<sub>q</sub></th><th class="num">A</th>' +
      '<th class="num">5/7</th><th>Sau lọc 5/7</th><th class="num">D</th><th class="col-raw">Dòng UART</th></tr></thead><tbody id="logBody"></tbody></table></div></section>';

    el.querySelectorAll("[data-f]").forEach(function (b) {
      b.addEventListener("click", function () {
        filter = b.getAttribute("data-f");
        el.querySelectorAll("[data-f]").forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
        renderEvents();
      });
    });
    el.querySelectorAll("[data-l]").forEach(function (b) {
      b.addEventListener("click", function () {
        logFilter = b.getAttribute("data-l");
        el.querySelectorAll("[data-l]").forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
        renderLog();
      });
    });
    var toggle = function (tr) {
      var id = Number(tr.getAttribute("data-id"));
      openId = openId === id ? null : id;
      renderEvents();
    };
    el.querySelector("#evBody").addEventListener("click", function (e) { var tr = e.target.closest("tr.clickable"); if (tr) toggle(tr); });
    el.querySelector("#evBody").addEventListener("keydown", function (e) {
      if (e.key !== "Enter" && e.key !== " ") return;
      var tr = e.target.closest("tr.clickable"); if (tr) { e.preventDefault(); toggle(tr); }
    });
    el.addEventListener("click", function (e) {
      var p = e.target.closest("[data-play]");
      if (p) { e.stopPropagation(); ClipPlayer.open(p.getAttribute("data-play")); return; }
      var d = e.target.closest("[data-del]");
      if (d) {
        e.stopPropagation();
        if (!confirm("Xóa video này khỏi máy? Không khôi phục được.")) return;
        fetch("api/recordings/" + encodeURIComponent(d.getAttribute("data-del")), { method: "DELETE" }).then(fetchClips);
      }
    }, true);
    el.querySelector("#evExport").addEventListener("click", exportCsv);
    el.querySelector("#logExport").addEventListener("click", exportLog);
  }

  function renderAll() {
    if (!visible) return;
    renderEvents();
    renderLog();
  }

  Store.on("events", function () { if (visible) renderEvents(); });
  Store.on("reset", function () { openId = null; renderAll(); });
  Store.on("history", renderAll);
  Store.on("rec", function () { if (visible) fetchClips(); });

  window.EventsPage = {
    show: function (el) {
      if (!root) build(el);
      visible = true;
      renderAll();
      clearInterval(timer);
      timer = setInterval(function () { if (visible) { renderLog(); if (Store.events.some(function (e) { return e.open; })) renderEvents(); } }, 1000);
      fetchClips();
      clearInterval(clipTimer);
      clipTimer = setInterval(function () { if (visible) { clipStatus = Store.status && Store.status.recorder || clipStatus; renderClips(); } }, 1000);
    },
    hide: function () { visible = false; clearInterval(timer); clearInterval(clipTimer); }
  };
})();
