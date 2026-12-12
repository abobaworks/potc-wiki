/* POTC Wiki client-side behaviour: search, item tooltips, sortable tables, toggles. */
(function () {
  "use strict";
  var ROOT = document.body.getAttribute("data-root") || "";
  var cache = {};

  function getJSON(name) {
    if (!cache[name]) {
      cache[name] = fetch(ROOT + "static/" + name).then(function (r) { return r.json(); });
    }
    return cache[name];
  }
  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function norm(s) { return String(s).toLowerCase().replace(/_/g, " ").trim(); }

  /* ---------- search scoring ---------- */
  function score(p, q, fulltext) {
    var t = norm(p.t), s = 0;
    var names = [t].concat((p.a || []).map(norm));
    names.forEach(function (n) {
      if (n === q) s = Math.max(s, 100);
      else if (n.indexOf(q) === 0) s = Math.max(s, 60);
      else if (n.split(/\s+/).some(function (w) { return w.indexOf(q) === 0; })) s = Math.max(s, 45);
      else if (n.indexOf(q) !== -1) s = Math.max(s, 30);
    });
    if (fulltext) {
      var b = p.b.toLowerCase();
      var words = q.split(/\s+/).filter(Boolean);
      if (words.length && words.every(function (w) { return b.indexOf(w) !== -1; })) {
        var hits = 0;
        words.forEach(function (w) { hits += b.split(w).length - 1; });
        s += 5 + Math.min(hits, 20);
      }
      if ((p.c || []).some(function (c) { return norm(c) === q; })) s += 10;
    }
    return s;
  }
  function search(index, q, fulltext) {
    q = norm(q);
    if (!q) return [];
    return index
      .map(function (p) { return { p: p, s: score(p, q, fulltext) }; })
      .filter(function (r) { return r.s > 0; })
      .sort(function (a, b) { return b.s - a.s || a.p.t.localeCompare(b.p.t); })
      .map(function (r) { return r.p; });
  }

  /* ---------- header search suggestions ---------- */
  var input = document.getElementById("search-input");
  var list = document.getElementById("search-suggest");
  var active = -1;

  function renderSuggest() {
    var q = input.value;
    if (!q.trim()) { list.hidden = true; return; }
    getJSON("search-index.json").then(function (index) {
      var res = search(index, q, false).slice(0, 8);
      var html = res.map(function (p) {
        return '<li><a href="' + ROOT + p.u + '">' + esc(p.t) +
          (p.c && p.c.length ? "<small>" + esc(p.c.join(", ")) + "</small>" : "") + "</a></li>";
      }).join("");
      html += '<li class="fulltext"><a href="' + ROOT + "special/Search/?fulltext=1&q=" +
        encodeURIComponent(q) + '">Search for pages containing <b>' + esc(q) + "</b></a></li>";
      list.innerHTML = html;
      list.hidden = false;
      active = -1;
    });
  }
  function setActive(i) {
    var items = list.querySelectorAll("li");
    if (!items.length) return;
    active = (i + items.length) % items.length;
    items.forEach(function (li, j) { li.classList.toggle("active", j === active); });
  }
  if (input) {
    input.addEventListener("input", renderSuggest);
    input.addEventListener("focus", renderSuggest);
    input.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown") { e.preventDefault(); setActive(active + 1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); setActive(active - 1); }
      else if (e.key === "Escape") { list.hidden = true; }
      else if (e.key === "Enter" && active >= 0) {
        e.preventDefault();
        var a = list.querySelectorAll("li a")[active];
        if (a) location.href = a.href;
      }
    });
    document.addEventListener("click", function (e) {
      if (!e.target.closest("#search")) list.hidden = true;
    });
  }

  /* ---------- Special:Search ---------- */
  var resultsEl = document.getElementById("search-results");
  if (resultsEl) {
    var params = new URLSearchParams(location.search);
    var q = params.get("q") || "";
    var pageInput = document.getElementById("search-page-input");
    pageInput.value = q;
    if (input) input.value = q;
    document.getElementById("search-page-form").addEventListener("submit", function (e) {
      e.preventDefault();
      location.search = "?fulltext=1&q=" + encodeURIComponent(pageInput.value);
    });
    if (q.trim()) {
      getJSON("search-index.json").then(function (index) {
        var nq = norm(q);
        // "Go" behaviour: an exact title match jumps straight to the article.
        if (!params.get("fulltext")) {
          var exact = index.filter(function (p) {
            return norm(p.t) === nq || (p.a || []).some(function (a) { return norm(a) === nq; });
          })[0];
          if (exact) { location.replace(ROOT + exact.u); return; }
        }
        var res = search(index, q, true);
        var words = nq.split(/\s+/).filter(Boolean);
        var html = "<p>" + (res.length ? "Showing " + res.length + " result" + (res.length > 1 ? "s" : "") :
          "There were no results matching the query.") + "</p>";
        html += res.map(function (p) {
          var b = p.b, lb = b.toLowerCase(), i = lb.indexOf(words[0] || "");
          var start = Math.max(0, i - 80);
          var snip = i >= 0 ? (start ? "…" : "") + b.substr(start, 220) + "…" : p.s;
          snip = esc(snip);
          words.forEach(function (w) {
            snip = snip.replace(new RegExp("(" + w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")", "gi"), "<mark>$1</mark>");
          });
          return '<div class="search-result"><div class="sr-title"><a href="' + ROOT + p.u + '">' + esc(p.t) +
            '</a></div><div class="sr-snippet">' + snip + '</div><div class="sr-meta">' +
            esc((p.c || []).join(" · ")) + "</div></div>";
        }).join("");
        resultsEl.innerHTML = html;
      });
    }
  }

  /* ---------- Special:Random ---------- */
  if (document.getElementById("random-msg")) {
    getJSON("search-index.json").then(function (index) {
      var p = index[Math.floor(Math.random() * index.length)];
      location.replace(ROOT + p.u);
    });
  }

  /* ---------- item tooltips ---------- */
  var tip = document.getElementById("item-tooltip");
  function placeTip(e) {
    var pad = 16, w = tip.offsetWidth, h = tip.offsetHeight;
    var x = e.clientX + pad, y = e.clientY + pad;
    if (x + w > window.innerWidth) x = e.clientX - w - pad;
    if (y + h > window.innerHeight) y = Math.max(4, window.innerHeight - h - 4);
    tip.style.left = Math.max(4, x) + "px";
    tip.style.top = y + "px";
  }
  document.querySelectorAll("a[data-item]").forEach(function (a) {
    // Don't pop up a tooltip for the item box you're already looking at.
    if (a.closest(".itembox")) return;
    a.addEventListener("mouseenter", function (e) {
      getJSON("items.json").then(function (items) {
        var h = items[a.getAttribute("data-item")];
        if (!h) return;
        tip.innerHTML = h.replace(/href="\.\.\/\.\.\//g, 'href="' + ROOT);
        tip.hidden = false;
        placeTip(e);
      });
    });
    a.addEventListener("mousemove", function (e) { if (!tip.hidden) placeTip(e); });
    a.addEventListener("mouseleave", function () { tip.hidden = true; });
  });

  /* ---------- sortable tables ---------- */
  document.querySelectorAll("table.wikitable").forEach(function (table) {
    var head = table.tHead ? table.tHead.rows[0] : null;
    var body = table.tBodies[0];
    if (!head || !body || body.rows.length < 3) return;
    table.classList.add("sortable");
    Array.prototype.forEach.call(head.cells, function (th, col) {
      th.addEventListener("click", function () {
        var asc = !th.classList.contains("asc");
        Array.prototype.forEach.call(head.cells, function (c) { c.classList.remove("asc", "desc"); });
        th.classList.add(asc ? "asc" : "desc");
        var rows = Array.prototype.slice.call(body.rows);
        rows.sort(function (r1, r2) {
          var a = r1.cells[col] ? r1.cells[col].textContent.trim() : "";
          var b = r2.cells[col] ? r2.cells[col].textContent.trim() : "";
          var na = parseFloat(a.replace(/[^\d.-]/g, "")), nb = parseFloat(b.replace(/[^\d.-]/g, ""));
          var cmp = (!isNaN(na) && !isNaN(nb) && /^\D{0,3}[\d.,-]/.test(a) && /^\D{0,3}[\d.,-]/.test(b))
            ? na - nb : a.localeCompare(b);
          return asc ? cmp : -cmp;
        });
        rows.forEach(function (r) { body.appendChild(r); });
      });
    });
  });

  /* ---------- toggles ---------- */
  document.querySelectorAll(".toctoggle").forEach(function (t) {
    t.addEventListener("click", function () {
      var toc = t.closest(".toc");
      toc.classList.toggle("collapsed");
      t.textContent = toc.classList.contains("collapsed") ? "[show]" : "[hide]";
    });
  });
  document.querySelectorAll(".navbox-toggle").forEach(function (t) {
    t.addEventListener("click", function () {
      var nb = t.closest(".navbox");
      nb.classList.toggle("collapsed");
      t.textContent = nb.classList.contains("collapsed") ? "[show]" : "[hide]";
    });
  });
  var menu = document.getElementById("menu-toggle");
  if (menu) menu.addEventListener("click", function () { document.body.classList.toggle("menu-open"); });
})();

/* Hit counter: shows GoatCounter view counts in the footer when wiki.yml sets
   a goatcounter code (and visitor counts are allowed in GoatCounter settings). */
document.addEventListener("DOMContentLoaded", function () {
  var gc = document.querySelector("script[data-goatcounter]");
  var out = document.getElementById("hit-counter");
  if (!gc || !out || !window.fetch) return;
  var base = gc.getAttribute("data-goatcounter").replace(/\/count$/, "/counter/");
  function get(path) {
    return fetch(base + encodeURIComponent(path) + ".json")
      .then(function (r) { return r.ok ? r.json() : { count: "0" }; })
      .then(function (j) { return j.count; }, function () { return null; });
  }
  Promise.all([get(location.pathname), get("TOTAL")]).then(function (c) {
    if (c[0] == null && c[1] == null) return;
    var parts = [];
    if (c[0] != null) parts.push("This page has been viewed " + c[0] + " times");
    if (c[1] != null) parts.push(c[1] + " views on the whole wiki");
    out.textContent = parts.join(" · ") + ".";
    out.hidden = false;
  });
});
