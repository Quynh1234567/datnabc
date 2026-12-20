/* Light/dark switch and the sliding menu pill. Presentation only. */
(function () {
  "use strict";
  var KEY = "fpga-dash-theme";
  var root = document.documentElement;

  // theme button
  var btn = document.getElementById("btnTheme");
  function label() {
    var dark = root.getAttribute("data-theme") === "dark";
    btn.setAttribute("aria-pressed", String(dark));
    btn.title = dark ? "Chuyển sang giao diện sáng" : "Chuyển sang giao diện tối";
  }
  btn.addEventListener("click", function () {
    var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
    root.classList.add("theme-switching");
    root.setAttribute("data-theme", next);
    try { localStorage.setItem(KEY, next); } catch (e) { /* storage unavailable */ }
    label();
    setTimeout(function () { root.classList.remove("theme-switching"); }, 500);
  });
  label();

  // layout switch for the overview page (CSS applies it from 1500px up)
  var LAYOUTS = [["camera", "Camera trung tâm"], ["control", "Phòng điều khiển"], ["hero", "Tiêu điểm"], ["rail", "Thanh biểu tượng"]];
  var LKEY = "fpga-dash-layout";
  var lbtn = document.getElementById("btnLayout");
  function layoutIndex() {
    var cur = root.getAttribute("data-layout");
    for (var i = 0; i < LAYOUTS.length; i++) if (LAYOUTS[i][0] === cur) return i;
    return 0;   // unknown stored value: fall back to the first layout
  }
  function setLayout(i) {
    root.setAttribute("data-layout", LAYOUTS[i][0]);
    document.getElementById("btnLayoutText").textContent = LAYOUTS[i][1];
    lbtn.title = "Bố cục: " + LAYOUTS[i][1] + ". Bấm để chuyển sang " + LAYOUTS[(i + 1) % LAYOUTS.length][1];
  }
  lbtn.addEventListener("click", function () {
    var i = (layoutIndex() + 1) % LAYOUTS.length;
    setLayout(i);
    try { localStorage.setItem(LKEY, LAYOUTS[i][0]); } catch (e) { /* storage unavailable */ }
    requestAnimationFrame(function () { place(false); });   // the rail layout resizes menu items
  });
  setLayout(layoutIndex());

  // sliding pill behind the active menu item
  var nav = document.querySelector(".nav");
  var pill = document.createElement("span");
  pill.className = "nav-pill";
  pill.setAttribute("aria-hidden", "true");
  nav.insertBefore(pill, nav.firstChild);
  nav.classList.add("has-pill");
  function place(animate) {
    var a = nav.querySelector(".nav-item.is-active");
    if (!a) { pill.style.height = "0"; return; }
    if (!animate) pill.style.transition = "none";
    pill.style.height = a.offsetHeight + "px";
    pill.style.transform = "translateY(" + a.offsetTop + "px)";
    if (!animate) { void pill.offsetWidth; pill.style.transition = ""; }
  }
  // router.js marks .is-active on hashchange; place the pill after it runs
  window.addEventListener("hashchange", function () { requestAnimationFrame(function () { place(true); }); });
  window.addEventListener("resize", function () { place(false); });
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { place(false); });
  place(false);
})();
