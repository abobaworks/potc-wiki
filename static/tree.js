/* Interactive Passive Skill Tree map (pan, zoom, hover, search). */
(function () {
  "use strict";
  var host = document.getElementById("tree-map");
  if (!host) return;
  var ROOT = document.body.getAttribute("data-root") || "";
  var svg = document.getElementById("tree-svg");
  var tip = document.getElementById("tree-tip");
  var search = document.getElementById("tree-search");
  var countEl = document.getElementById("tree-count");
  var NS = "http://www.w3.org/2000/svg";
  var R = { small: 26, notable: 40, keystone: 58, jewel: 38, gateway: 38 };

  fetch(ROOT + "static/tree.json").then(function (r) { return r.json(); }).then(draw);

  function el(name, attrs) {
    var e = document.createElementNS(NS, name);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    return e;
  }
  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; });
  }

  function draw(tree) {
    var byId = {}, minX = 1e9, minY = 1e9, maxX = -1e9, maxY = -1e9;
    tree.nodes.forEach(function (n) {
      byId[n.i] = n;
      minX = Math.min(minX, n.x); maxX = Math.max(maxX, n.x);
      minY = Math.min(minY, n.y); maxY = Math.max(maxY, n.y);
    });
    var pad = 300;
    var full = { x: minX - pad, y: minY - pad, w: maxX - minX + 2 * pad, h: maxY - minY + 2 * pad };
    var view = { x: full.x, y: full.y, w: full.w, h: full.h };
    var gEdges = el("g", {}), gNodes = el("g", {});
    svg.appendChild(gEdges); svg.appendChild(gNodes);

    tree.edges.forEach(function (e) {
      var a = byId[e[0]], b = byId[e[1]];
      if (!a || !b) return;
      gEdges.appendChild(el("line", { "class": "edge", x1: a.x, y1: a.y, x2: b.x, y2: b.y }));
    });
    var starts = {};
    (tree.start || []).forEach(function (s) { starts[s] = 1; });
    tree.nodes.forEach(function (n) {
      var c = el("circle", { cx: n.x, cy: n.y, r: R[n.t] || 26, "class": "node " + n.t + (starts[n.i] ? " start" : "") });
      c._n = n; n._el = c;
      gNodes.appendChild(c);
    });

    function apply() { svg.setAttribute("viewBox", view.x + " " + view.y + " " + view.w + " " + view.h); }
    function fit() {
      var box = svg.getBoundingClientRect(), ar = box.width / box.height;
      view = { x: full.x, y: full.y, w: full.w, h: full.h };
      if (view.w / view.h < ar) { var w = view.h * ar; view.x -= (w - view.w) / 2; view.w = w; }
      else { var h = view.w / ar; view.y -= (h - view.h) / 2; view.h = h; }
      apply();
    }
    fit();
    window.addEventListener("resize", fit);

    function toSvg(clientX, clientY) {
      var box = svg.getBoundingClientRect();
      return { x: view.x + (clientX - box.left) / box.width * view.w, y: view.y + (clientY - box.top) / box.height * view.h };
    }
    function zoom(f, cx, cy) {
      var p = toSvg(cx, cy);
      var nw = Math.min(full.w * 2, Math.max(600, view.w * f)), k = nw / view.w;
      view.x = p.x - (p.x - view.x) * k; view.y = p.y - (p.y - view.y) * k;
      view.w *= k; view.h *= k;
      apply();
    }
    svg.addEventListener("wheel", function (e) { e.preventDefault(); zoom(e.deltaY > 0 ? 1.2 : 1 / 1.2, e.clientX, e.clientY); }, { passive: false });

    // Pan with mouse or one finger; pinch with two fingers.
    var pointers = {}, last = null, pinch = null, moved = false;
    svg.addEventListener("pointerdown", function (e) {
      svg.setPointerCapture(e.pointerId);
      pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
      last = { x: e.clientX, y: e.clientY }; moved = false;
      svg.classList.add("dragging");
    });
    svg.addEventListener("pointermove", function (e) {
      if (!pointers[e.pointerId]) { hover(e); return; }
      pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
      var ids = Object.keys(pointers);
      if (ids.length === 2) {
        var a = pointers[ids[0]], b = pointers[ids[1]];
        var d = Math.hypot(a.x - b.x, a.y - b.y);
        if (pinch) zoom(pinch / d, (a.x + b.x) / 2, (a.y + b.y) / 2);
        pinch = d; moved = true; return;
      }
      var box = svg.getBoundingClientRect();
      var dx = (e.clientX - last.x) / box.width * view.w, dy = (e.clientY - last.y) / box.height * view.h;
      if (Math.abs(e.clientX - last.x) + Math.abs(e.clientY - last.y) > 2) moved = true;
      view.x -= dx; view.y -= dy; last = { x: e.clientX, y: e.clientY };
      apply();
    });
    function up(e) {
      delete pointers[e.pointerId]; pinch = null;
      if (!Object.keys(pointers).length) svg.classList.remove("dragging");
      if (!moved && e.target._n && e.target._n.u) location.href = ROOT + e.target._n.u;
    }
    svg.addEventListener("pointerup", up);
    svg.addEventListener("pointercancel", up);
    svg.addEventListener("pointerleave", function () { tip.hidden = true; });

    var kinds = { small: "Passive", notable: "Notable", keystone: "Keystone", jewel: "Jewel Socket", gateway: "Gateway" };
    function hover(e) {
      var n = e.target._n;
      if (!n) { tip.hidden = true; return; }
      tip.innerHTML = '<div class="tt-name">' + esc(n.n) + '</div><div class="tt-kind">' + kinds[n.t] + "</div>" +
        (n.d ? '<div class="tt-desc">' + esc(n.d).replace(/\n/g, "<br>") + "</div>" : "");
      tip.hidden = false;
      var hb = host.getBoundingClientRect();
      var x = e.clientX - hb.left + 14, y = e.clientY - hb.top + 14;
      if (x + tip.offsetWidth > hb.width) x = e.clientX - hb.left - tip.offsetWidth - 14;
      tip.style.left = x + "px"; tip.style.top = y + "px";
    }

    function runSearch() {
      var q = search.value.trim().toLowerCase(), hits = 0;
      tree.nodes.forEach(function (n) {
        var hit = q && (n.n.toLowerCase().indexOf(q) !== -1 || (n.d || "").toLowerCase().indexOf(q) !== -1);
        n._el.classList.toggle("hit", !!hit);
        if (hit) hits++;
      });
      svg.classList.toggle("searching", !!q);
      countEl.textContent = q ? hits + " match" + (hits === 1 ? "" : "es") : "";
    }
    search.addEventListener("input", runSearch);

    // #node=<id> focuses a node (used by keystone/notable pages).
    var m = /node=([\w-]+)/.exec(location.hash);
    if (m && byId[m[1]]) {
      var n = byId[m[1]];
      n._el.classList.add("focus");
      svg.classList.add("searching");
      view.w = 3000; view.h = 3000 * svg.getBoundingClientRect().height / svg.getBoundingClientRect().width;
      view.x = n.x - view.w / 2; view.y = n.y - view.h / 2;
      apply();
    }
  }
})();
