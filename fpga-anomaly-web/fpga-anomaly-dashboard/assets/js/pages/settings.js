/* Settings: data source of the backend (DEMO / replay / LIVE) and display preferences of this browser. */
(function () {
  "use strict";

  var root = null, visible = false, dirty = false, recDirty = false;

  function renderRec() {
    var nb = !Store.viaBackend, st = Store.status && Store.status.recorder;
    $("recNoBackend").hidden = !nb;
    $("recForm").hidden = nb || !st;
    if (nb || !st) return;
    var c = st.settings;
    if (!recDirty) {
      $("recEnabled").checked = !!c.enabled;
      $("recPre").value = c.pre_s; $("recPost").value = c.post_s; $("recMax").value = c.max_s; $("recMb").value = c.max_total_mb;
    }
    $("recInfo").textContent = "Thư mục lưu: " + st.folder + " · " + (st.recording ? "đang ghi" : "không ghi") +
      " · đã ghi trong phiên này: " + st.counters.clips + " video" + (st.last_error ? " · lỗi gần nhất: " + st.last_error : "");
  }   // dirty: the user is editing, do not overwrite the form

  function $(id) { return root.querySelector("#" + id); }

  // Backend error messages are in English; show them in Vietnamese
  function viErr(t) {
    if (!t) return t;
    if (/needs a COM port/.test(t)) return "Chế độ trực tiếp cần chọn cổng COM.";
    var m = /replay file not found: (.*)/.exec(t);
    if (m) return "Không tìm thấy file phát lại: " + m[1];
    m = /unsupported baud rate: (.*)/.exec(t);
    if (m) return "Tốc độ baud không hỗ trợ: " + m[1];
    if (/mode must be/.test(t)) return "Chế độ không hợp lệ.";
    if (/ESP32 port must differ/.test(t)) return "Cổng ESP32 phải khác cổng FPGA.";
    m = /unsupported ESP32 baud rate: (.*)/.exec(t);
    if (m) return "Baud cổng ESP32 không hỗ trợ: " + m[1];
    return t;
  }

  function msg(text, kind) {
    var m = $("stMsg");
    m.className = "msg msg-" + kind;
    m.textContent = text;
    m.hidden = !text;
  }

  function currentKind() {
    if (Store.mode === "live") return "live";
    return Store.sourceKind === "replay" ? "replay" : "demo";
  }

  function syncForm() {
    if (!Store.viaBackend) return;
    var cfg = Store.config || {};
    if (!dirty) {
      var r = root.querySelector('input[name="src"][value="' + currentKind() + '"]');
      if (r) r.checked = true;
      if (cfg.replay) $("stReplay").value = cfg.replay;
      if (cfg.port) $("stPortManual").value = cfg.port;
      if (cfg.baud) $("stBaud").value = String(cfg.baud);
      if (cfg.esp_baud) $("stEspBaud").value = String(cfg.esp_baud);
      $("stEsp").setAttribute("data-want", cfg.esp_port || "");
      if ($("stEsp").options.length) {
        var es = $("stEsp"), want = cfg.esp_port || "";
        if (want && ![].some.call(es.options, function (o) { return o.value === want; }))
          es.insertAdjacentHTML("beforeend", '<option value="' + UI.esc(want) + '">' + UI.esc(want) + " (đang dùng, không có trong danh sách)</option>");
        es.value = want;
      }
      $("stClock").value = cfg.clock_mhz || "";
      showFields();
    }
    var st = Store.status, src = (st && st.data_source) || {};
    $("stNow").innerHTML = "Hiện tại: " + UI.sourceBadge() + (Store.mode === "live" ? ' <span class="note">' + UI.esc((src.port || "") + " · " + UI.state(src.state)) + "</span>" : "");
  }

  function showFields() {
    var kind = (root.querySelector('input[name="src"]:checked') || {}).value;
    $("fsReplay").hidden = kind !== "replay";
    $("fsLive").hidden = kind !== "live";
    // the page may have been opened before the backend reported LIVE: load the port lists once they are needed
    if (kind === "live" && Store.viaBackend && !$("stPort").options.length && !loadingPorts) loadPorts();
  }

  var loadingPorts = false;
  function loadPorts() {
    loadingPorts = true;
    setTimeout(function () { loadingPorts = false; }, 3000);
    var sel = $("stPort");
    sel.innerHTML = "<option value=\"\">Đang tìm…</option>";
    fetch("api/ports", { cache: "no-store" }).then(function (r) { return r.json(); }).then(function (d) {
      var espSel = $("stEsp"), espWant = (dirty && espSel.value) || espSel.getAttribute("data-want") || (Store.config && Store.config.esp_port) || "";
      espSel.innerHTML = '<option value="">Không dùng (không hiện ảnh camera)</option>' + d.ports.map(function (p) {
        return '<option value="' + UI.esc(p.device) + '">' + UI.esc(p.device + " — " + p.description) + "</option>";
      }).join("");
      if (espWant && !d.ports.some(function (p) { return p.device === espWant; })) espSel.insertAdjacentHTML("beforeend", '<option value="' + UI.esc(espWant) + '">' + UI.esc(espWant) + " (đang dùng, không có trong danh sách)</option>");
      espSel.value = espWant;
      if (!d.ports.length) {
        var cur = $("stPortManual").value;
        sel.innerHTML = '<option value="">Không tìm thấy cổng nào — gõ tên cổng ở ô bên dưới</option>' + (cur ? '<option value="' + UI.esc(cur) + '" selected>' + UI.esc(cur) + " (đang dùng)</option>" : "");
        return;
      }
      sel.innerHTML = d.ports.map(function (p) {
        return '<option value="' + UI.esc(p.device) + '">' + UI.esc(p.device + " — " + p.description) + "</option>";
      }).join("");
      var want = $("stPortManual").value || (Store.config && Store.config.port);
      var has = want && d.ports.some(function (p) { return p.device === want; });
      if (has) sel.value = want;
      else if (want) sel.insertAdjacentHTML("afterbegin", '<option value="' + UI.esc(want) + '" selected>' + UI.esc(want) + " (đang dùng, không có trong danh sách)</option>");
      else $("stPortManual").value = sel.value;
    }).catch(function () { sel.innerHTML = '<option value="">Không lấy được danh sách cổng</option>'; });
  }

  function apply() {
    var kind = (root.querySelector('input[name="src"]:checked') || {}).value;
    var body = { mode: kind === "live" ? "live" : "demo" };
    if (kind === "replay") {
      body.replay = $("stReplay").value.trim();
      if (!body.replay) { msg("Nhập đường dẫn file CSV hoặc file log trên máy đang chạy backend.", "err"); return; }
    }
    if (kind === "live") {
      body.port = $("stPortManual").value.trim() || $("stPort").value;
      if (!body.port) { msg("Chọn cổng COM của bo FPGA.", "err"); return; }
      body.baud = Number($("stBaud").value);
      body.esp_port = $("stEsp").value || "";
      body.esp_baud = Number($("stEspBaud").value);
      if (body.esp_port && body.esp_port === body.port) { msg("Cổng ESP32 phải khác cổng FPGA.", "err"); return; }
    }
    var clk = $("stClock").value.trim();
    body.clock_mhz = clk ? Number(clk) : 0;
    if (clk && !(Number(clk) > 0 && Number(clk) < 1000)) { msg("Xung nhịp phải là một số MHz, ví dụ 63.", "err"); return; }
    $("stApply").disabled = true;
    msg("Đang chuyển…", "warn");
    fetch("api/mode", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
      .then(function (res) {
        $("stApply").disabled = false;
        if (!res.ok) { msg(viErr(res.d.detail) || "Backend không chấp nhận thay đổi.", "err"); return; }
        dirty = false;
        msg(kind === "live" ? "Đã chạy chế độ trực tiếp: FPGA " + body.port + (body.esp_port ? ", ESP32 " + body.esp_port + " (ảnh camera hiện sau khoảng 3 s)" : "") + ". Xem các thẻ ở trang Tổng quan."
          : kind === "replay" ? "Đang phát lại file. Dữ liệu được ghi nhãn DEMO." : "Đã chạy dữ liệu giả lập.", "ok");
      })
      .catch(function () { $("stApply").disabled = false; msg("Backend không trả lời.", "err"); });
  }

  function renderPrefs() {
    var p = Store.prefs;
    root.querySelectorAll("[data-win]").forEach(function (b) { b.setAttribute("aria-pressed", String(Number(b.getAttribute("data-win")) === p.chartWindowS)); });
    root.querySelectorAll("[data-rows]").forEach(function (b) { b.setAttribute("aria-pressed", String(Number(b.getAttribute("data-rows")) === p.eventRows)); });
    $("stAnim").checked = !!p.animateCamera;
    $("stSwapUV").checked = !!p.swapUV;
  }

  function renderModel() {
    var st = Store.status, cfg = Store.config;
    if (!st || !st.model) { $("stModel").innerHTML = '<p class="note">Chỉ có khi backend đang chạy.</p>'; return; }
    var m = st.model;
    $("stModel").innerHTML = '<dl class="kv">' +
      "<dt>THR_Q</dt><dd>" + m.thr_q + " (" + UI.fix(m.thr, 6) + ')<span class="src">cờ bất thường A = 1 khi f_q &lt; THR_Q (FPGA tính)</span></dd>' +
      "<dt>RHO_Q</dt><dd>" + m.rho_q + " (" + UI.fix(m.rho_q / Math.pow(2, m.acc_frac), 6) + ')<span class="src">f_q nhỏ nhất có thể là −RHO_Q vì mọi α ≥ 0</span></dd>' +
      "<dt>Giải mã F</dt><dd>f_q = F / 2^" + m.acc_frac + '<span class="src">chính xác khi f_q dưới ' + (m.fq_valid_below ? UI.fix(m.fq_valid_below, 5) : "—") + "; từ mức đó trở lên, chỉ nhìn F không phát hiện được tràn</span></dd>" +
      "<dt>Đọc từ</dt><dd>" + UI.esc(m.source) + '<span class="src">chạy backend với --params-vh để dùng tham số của bitstream khác</span></dd>' +
      "<dt>Bộ lọc quyết định</dt><dd>" + st.filter.min_votes + " trong " + st.filter.window + ' cờ, tắt khi còn ≤ 1<span class="src">chạy trên FPGA (alarm57.v), gửi lên qua trường L. Máy tính chỉ hiển thị</span></dd>' +
      "<dt>Phiên bản</dt><dd>giao diện " + UI.esc(Store.version) + " · backend " + UI.esc(st.version || "—") + '<span class="src">hai số phải giống nhau; khác nhau thì bấm Ctrl+F5</span></dd>' +
      (cfg ? "<dt>Số kết quả lưu</dt><dd>" + UI.num(cfg.history_max) + '<span class="src">trong bộ nhớ backend; kết quả cũ hơn bị xóa</span></dd>' : "") +
      "</dl>";
  }

  function build(el) {
    root = el;
    el.innerHTML =
      '<header class="page-head"><div><h2>Cài đặt</h2><p>Nguồn dữ liệu của backend và tùy chọn hiển thị trên trình duyệt này.</p></div></header>' +
      '<section class="card panel"><header class="panel-head"><div><h2>Nguồn dữ liệu</h2><p class="panel-sub" id="stNow"></p></div></header>' +
      '<div id="stNoBackend" hidden><div class="empty-state"><strong>Backend chưa chạy</strong>Trang này đang được mở trực tiếp từ file. Chạy lệnh “python run.py” trong thư mục backend rồi mở http://localhost:8000.</div></div>' +
      '<form class="form" id="stForm" novalidate>' +
      '<div class="radio-cards" role="radiogroup" aria-label="Nguồn dữ liệu">' +
      '<label class="radio-card"><input type="radio" name="src" value="demo"><span><strong>Dữ liệu giả lập</strong><small>Điểm số tự sinh, ghi nhãn DEMO. Không cần bo.</small></span></label>' +
      '<label class="radio-card"><input type="radio" name="src" value="replay"><span><strong>Phát lại file</strong><small>fpga_results.csv do 27_demo_monitor.py ghi, hoặc file log UART. Ghi nhãn DEMO.</small></span></label>' +
      '<label class="radio-card"><input type="radio" name="src" value="live"><span><strong>Bo FPGA trực tiếp</strong><small>Đọc cổng COM của Tang Nano 20K.</small></span></label></div>' +
      '<div id="fsReplay" hidden><label class="field"><span>Đường dẫn file</span><input type="text" id="stReplay" placeholder="D:\\datn\\...\\fpga_results.csv" autocomplete="off">' +
      "<small>Đường dẫn trên máy đang chạy backend.</small></label></div>" +
      '<div id="fsLive" hidden class="form"><div class="row"><label class="field"><span>Cổng COM</span><select id="stPort"></select></label>' +
      '<button class="btn" type="button" id="stRefresh">Tìm lại cổng</button></div>' +
      '<div class="row"><label class="field"><span>Tên cổng</span><input type="text" id="stPortManual" placeholder="COM5" autocomplete="off"><small>Tự điền khi chọn trong danh sách; gõ vào đây nếu cổng không có trong danh sách.</small></label>' +
      '<label class="field"><span>Tốc độ baud</span><select id="stBaud">' + [9600, 57600, 115200, 230400, 460800, 921600].map(function (b) { return '<option value="' + b + '"' + (b === 115200 ? " selected" : "") + ">" + b + (b === 115200 ? " (đúng với FPGA)" : "") + "</option>"; }).join("") + "</select></label></div>" +
      '<div class="row"><label class="field"><span>Cổng ESP32 (ảnh camera, không bắt buộc)</span><select id="stEsp"></select>' +
      "<small>Cổng của ESP32-S3, thường là USB-Enhanced-SERIAL CH343. Mở cổng này sẽ khởi động lại ESP32.</small></label>" +
      '<label class="field"><span>Baud cổng ESP32</span><select id="stEspBaud">' + [921600, 1500000, 2000000].map(function (b) { return '<option value="' + b + '"' + (b === 2000000 ? " selected" : "") + ">" + b + (b === 2000000 ? " (firmware hiện tại)" : "") + "</option>"; }).join("") + "</select></label></div>" +
      '<p class="note">Đóng 27_demo_monitor.py, launcher và mọi chương trình serial monitor trước: mỗi cổng COM chỉ một chương trình mở được.</p></div>' +
      '<label class="field"><span>Xung nhịp để đổi chu kỳ ra ms (MHz, không bắt buộc)</span><input type="number" id="stClock" min="1" max="999" step="0.1" placeholder="63">' +
      "<small>Dùng cho tới khi bo gửi dòng SD (chỉ có sau khi reset). Bitstream hs_scene_fast chạy ở 63 MHz. Để trống thì chỉ hiện số chu kỳ.</small></label>" +
      '<div class="row"><button class="btn btn-primary" type="submit" id="stApply">Áp dụng</button><span class="note" style="margin:0">Khi đổi nguồn, các kết quả và sự kiện đang lưu sẽ bị xóa.</span></div>' +
      '<div class="msg" id="stMsg" role="status" hidden></div></form></section>' +
      '<section class="card panel" id="recCard"><header class="panel-head"><div><h2>Tự ghi video khi bất thường</h2>' +
      '<p class="panel-sub">Ghi ảnh camera ESP32 thành file AVI mỗi khi bộ lọc 5/7 báo động. Chỉ ở chế độ trực tiếp có cổng ESP32.</p></div></header>' +
      '<div id="recNoBackend" hidden><p class="note">Cần chạy backend.</p></div>' +
      '<form class="form" id="recForm" novalidate>' +
      '<label class="switch"><input type="checkbox" id="recEnabled"><span>Bật tự ghi</span><small>tắt thì không ghi video mới; video đã ghi vẫn giữ</small></label>' +
      '<div class="row">' +
      '<label class="field"><span>Ghi trước báo động (giây)</span><input type="number" id="recPre" min="0" max="30" step="1"><small>0–30; lấy từ bộ đệm ảnh</small></label>' +
      '<label class="field"><span>Ghi thêm sau khi hết báo động (giây)</span><input type="number" id="recPost" min="0" max="60" step="1"><small>0–60; báo động lại trong lúc này thì ghi chung một video</small></label>' +
      "</div><div class=\"row\">" +
      '<label class="field"><span>Độ dài tối đa một video (giây)</span><input type="number" id="recMax" min="5" max="600" step="5"><small>5–600; dài hơn thì tách video mới</small></label>' +
      '<label class="field"><span>Giới hạn dung lượng thư mục (MB)</span><input type="number" id="recMb" min="20" max="100000" step="10"><small>vượt quá thì tự xóa video cũ nhất</small></label>' +
      "</div>" +
      '<p class="note" id="recInfo"></p>' +
      '<div class="row"><button class="btn btn-primary" type="submit" id="recSave">Lưu cài đặt tự ghi</button><a class="btn" href="#/events">Xem video đã ghi</a></div>' +
      '<div class="msg" id="recMsg" role="status" hidden></div></form></section>' +
      '<section class="grid-2e"><article class="card panel"><header class="panel-head"><div><h2>Hiển thị</h2><p class="panel-sub">Chỉ lưu trên trình duyệt này.</p></div></header><div class="form">' +
      '<div class="field"><span>Biểu đồ điểm ở trang Tổng quan</span><div class="seg" role="group" aria-label="Độ dài biểu đồ"><button type="button" data-win="30">30 s</button><button type="button" data-win="60">60 s</button><button type="button" data-win="120">120 s</button></div></div>' +
      '<div class="field"><span>Số dòng ở bảng “Kết quả gần đây”</span><div class="seg" role="group" aria-label="Số dòng"><button type="button" data-rows="20">20</button><button type="button" data-rows="40">40</button><button type="button" data-rows="100">100</button></div></div>' +
      '<label class="check"><input type="checkbox" id="stAnim"> Cho hình minh họa trong khung camera chuyển động (chỉ ở chế độ DEMO)</label>' +
      '<label class="check"><input type="checkbox" id="stSwapUV"> Đổi chỗ U/V của ảnh camera (khi màu da ra xanh hoặc tím; chỉ với ảnh dạng YUV)</label>' +
      '<div><button class="btn" type="button" id="stReset">Khôi phục mặc định</button></div></div></article>' +
      '<article class="card panel"><header class="panel-head"><div><h2>Mô hình và bộ lọc</h2><p class="panel-sub">Chỉ để xem. Được đặt khi khởi động backend.</p></div></header><div id="stModel"></div></article></section>';

    root.querySelectorAll('input[name="src"]').forEach(function (r) { r.addEventListener("change", function () { showFields(); if (r.value === "live") loadPorts(); }); });
    $("stRefresh").addEventListener("click", loadPorts);
    $("stPort").addEventListener("change", function () { $("stPortManual").value = $("stPort").value; });
    $("stForm").addEventListener("submit", function (e) { e.preventDefault(); apply(); });
    $("stForm").addEventListener("input", function () { dirty = true; });
    $("stForm").addEventListener("change", function () { dirty = true; });
    root.querySelectorAll("[data-win]").forEach(function (b) { b.addEventListener("click", function () { Store.savePrefs({ chartWindowS: Number(b.getAttribute("data-win")) }); renderPrefs(); }); });
    root.querySelectorAll("[data-rows]").forEach(function (b) { b.addEventListener("click", function () { Store.savePrefs({ eventRows: Number(b.getAttribute("data-rows")) }); renderPrefs(); }); });
    $("stAnim").addEventListener("change", function () { Store.savePrefs({ animateCamera: $("stAnim").checked }); });
    $("stSwapUV").addEventListener("change", function () { Store.savePrefs({ swapUV: $("stSwapUV").checked }); });
    $("stReset").addEventListener("click", function () { Store.savePrefs(Object.assign({}, Store.prefDefaults)); renderPrefs(); });
    $("recForm").addEventListener("input", function () { recDirty = true; });
    $("recForm").addEventListener("submit", function (e) {
      e.preventDefault();
      var body = { enabled: $("recEnabled").checked, pre_s: Number($("recPre").value), post_s: Number($("recPost").value),
                   max_s: Number($("recMax").value), max_total_mb: Number($("recMb").value) };
      var m = $("recMsg");
      fetch("api/record-settings", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) })
        .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
        .then(function (res) {
          m.hidden = false;
          if (!res.ok) {
            var t = res.d.detail || "";
            var mm = /(\w+) must be between (\S+) and (\S+)/.exec(t);
            var names = { pre_s: "Ghi trước báo động", post_s: "Ghi thêm sau báo động", max_s: "Độ dài tối đa", max_total_mb: "Giới hạn dung lượng" };
            m.className = "msg msg-err";
            m.textContent = mm ? names[mm[1]] + " phải từ " + mm[2] + " đến " + mm[3] + "." : "Backend không chấp nhận: " + t;
            return;
          }
          recDirty = false;
          m.className = "msg msg-ok";
          m.textContent = "Đã lưu. " + (res.d.enabled ? "Tự ghi đang bật." : "Tự ghi đang tắt.");
        }).catch(function () { m.hidden = false; m.className = "msg msg-err"; m.textContent = "Backend không trả lời."; });
    });
  }

  function render() {
    if (!visible) return;
    var nb = !Store.viaBackend;
    $("stNoBackend").hidden = !nb;
    $("stForm").hidden = nb;
    if (nb) $("stNow").innerHTML = "Hiện tại: " + UI.sourceBadge();
    syncForm();
    renderPrefs();
    renderModel();
    renderRec();
  }

  Store.on("status", function () { if (visible) render(); });
  Store.on("config", function () { if (visible) { syncForm(); renderModel(); } });

  window.SettingsPage = {
    show: function (el) {
      if (!root) build(el);
      visible = true;
      render();
      if (currentKind() === "live") loadPorts();
    },
    hide: function () { visible = false; }
  };
})();
