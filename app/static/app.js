/* EDLIZ Clinical Guide - single-page front end (no frameworks, no external requests). */
(function () {
  "use strict";

  var $ = function (sel) { return document.querySelector(sel); };
  var QUICK_TOPICS = ["Uncomplicated malaria", "Hypertension", "Tuberculosis", "Antiretroviral therapy", "Type 2 diabetes",
    "Pneumonia in children", "Pre-eclampsia", "Snake bite", "Diarrhoea and dehydration", "Asthma"];
  var EXAMPLES = [
    "First-line treatment for uncomplicated malaria in a 15 kg child?",
    "How is severe pre-eclampsia managed and when should I refer?",
    "Which antihypertensive should I start for a newly diagnosed adult?",
    "What is the first-line ART regimen for adults?",
    "How do I manage an adult with severe dehydration from diarrhoea?",
  ];
  var state = { lastQuery: "", sources: [] };

  // ---------- helpers ----------
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function pages(a, b) { return a === b ? "p. " + a : "pp. " + a + "–" + b; }
  function api(path, opts) {
    return fetch(path, Object.assign({ credentials: "same-origin", headers: { "Accept": "application/json" } }, opts || {}))
      .then(function (r) {
        if (r.status === 401) { window.location.href = "/login"; throw new Error("Signed out"); }
        return r.json().then(function (body) {
          if (!r.ok) { var e = new Error(body.detail || "Request failed"); e.body = body; throw e; }
          return body;
        });
      });
  }
  // search snippets come back with <mark> tags around matches: escape everything, then restore only those tags
  function snippet(s) { return esc(s).replace(/&lt;mark&gt;/g, "<mark>").replace(/&lt;\/mark&gt;/g, "</mark>"); }

  // Minimal, safe rendering of the AI's answer: **bold**, "- " bullets, [S#] citations.
  function renderAnswer(text) {
    var lines = String(text || "").split(/\r?\n/), html = [], inList = false;
    function inline(s) {
      return esc(s)
        .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
        .replace(/\[S(\d+)\]/g, function (m, n) {
          var src = state.sources[Number(n) - 1];
          if (!src) return m;
          return '<a class="cite" href="#/section/' + src.section_id + '" title="' + esc(src.section + " (" + pages(src.page_start, src.page_end) + ")") + '">S' + n + "</a>";
        });
    }
    lines.forEach(function (line) {
      var t = line.trim();
      var bullet = /^[-*•]\s+/.test(t);
      if (bullet) {
        if (!inList) { html.push("<ul>"); inList = true; }
        html.push("<li>" + inline(t.replace(/^[-*•]\s+/, "")) + "</li>");
        return;
      }
      if (inList) { html.push("</ul>"); inList = false; }
      if (t) html.push("<p>" + inline(t.replace(/^#+\s*/, "")) + "</p>");
    });
    if (inList) html.push("</ul>");
    return html.join("");
  }

  // ---------- views ----------
  var VIEWS = ["search", "ask", "chapters", "chapter", "section", "page", "medicines"];
  function show(view, tab) {
    VIEWS.forEach(function (v) { $("#view-" + v).hidden = v !== view; });
    document.querySelectorAll(".tabs a").forEach(function (a) {
      if (a.dataset.tab === tab) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
    window.scrollTo(0, 0);
  }

  function route() {
    var hash = window.location.hash.replace(/^#\/?/, "");
    var parts = hash.split("?"), path = parts[0].split("/"), params = new URLSearchParams(parts[1] || "");
    switch (path[0]) {
      case "ask": show("ask", "ask"); if (params.get("q")) { $("#question").value = params.get("q"); runAsk(); } else { $("#question").focus(); } break;
      case "chapters": show("chapters", "chapters"); loadChapters(); break;
      case "chapter": show("chapter", "chapters"); loadChapter(Number(path[1])); break;
      case "section": show("section", "chapters"); loadSection(Number(path[1])); break;
      case "page": show("page", "medicines"); loadPage(Number(path[1])); break;
      case "medicines": show("medicines", "medicines"); loadMedicines(params.get("letter") || "A"); break;
      default:
        show("search", "search");
        $("#view-search").classList.toggle("searched", !!params.get("q"));
        if (params.get("q")) runSearch(params.get("q"));
        else { $("#results").innerHTML = ""; $("#search-status").textContent = ""; $("#ask-suggest").hidden = true; }
    }
  }

  // ---------- search ----------
  function runSearch(q) {
    q = (q || "").trim();
    if (!q) return;
    state.lastQuery = q;
    $("#q").value = q; $("#top-q").value = q;
    var status = $("#search-status");
    status.className = "status"; status.innerHTML = '<span class="spinner"></span>Searching…';
    $("#results").innerHTML = ""; $("#ask-suggest").hidden = true;
    api("/api/search?q=" + encodeURIComponent(q)).then(function (data) {
      var res = data.results || [];
      status.textContent = res.length
        ? res.length + (res.length === 1 ? " section" : " sections") + " found" + (data.mode === "OR" ? " (showing partial matches)" : "")
        : "Nothing found. Try another word, a medicine name, or ask the AI.";
      $("#results").innerHTML = res.map(function (r) {
        var where = (r.chapter_number ? "Ch. " + esc(r.chapter_number) + " · " : "") + esc(r.chapter) + " · " + pages(r.page_start, r.page_end);
        return '<li class="result"><a href="#/section/' + r.section_id + '"><span class="where">' + where + "</span><h2>" + esc(r.section) +
          "</h2><p>" + snippet(r.snippet) + "</p></a></li>";
      }).join("");
      $("#ask-suggest").hidden = false;
    }).catch(function (e) { status.className = "status error"; status.textContent = e.message; });
  }

  function goSearch(q) {
    q = (q || "").trim();
    if (!q) return;
    var target = "#/?q=" + encodeURIComponent(q);
    if (window.location.hash === target) runSearch(q); else window.location.hash = target;
  }

  // ---------- ask ----------
  function runAsk() {
    var q = $("#question").value.trim();
    if (q.length < 3) return;
    var btn = $("#ask-btn"), status = $("#ask-status");
    btn.disabled = true;
    status.className = "status"; status.innerHTML = '<span class="spinner"></span>Reading EDLIZ and preparing an answer…';
    $("#answer").hidden = true;
    api("/api/ask", { method: "POST", headers: { "Content-Type": "application/json", "Accept": "application/json" }, body: JSON.stringify({ question: q }) })
      .then(function (data) {
        state.sources = data.sources || [];
        status.textContent = "";
        $("#answer-body").innerHTML = renderAnswer(data.answer);
        $("#answer-sources").innerHTML = state.sources.map(function (s) {
          return '<li><a href="#/section/' + s.section_id + '">' + esc(s.section) + "</a> <span class=\"muted\">— " +
            (s.chapter_number ? "Ch. " + esc(s.chapter_number) + " " : "") + esc(s.chapter) + ", " + pages(s.page_start, s.page_end) + "</span></li>";
        }).join("");
        $("#answer-meta").textContent = "AI-generated from the EDLIZ passages listed above" + (data.provider ? " (" + data.provider + ")" : "") +
          ". Check doses against the guideline text before prescribing.";
        $("#answer").hidden = false;
        refreshMe();
      })
      .catch(function (e) {
        status.className = "status error";
        status.textContent = e.message;
        if (e.body && e.body.sources && e.body.sources.length) {
          state.sources = e.body.sources;
          $("#answer-body").innerHTML = "<p>The AI is not available right now. These EDLIZ sections match your question:</p>";
          $("#answer-sources").innerHTML = e.body.sources.map(function (s) {
            return '<li><a href="#/section/' + s.section_id + '">' + esc(s.section) + '</a> <span class="muted">— ' + esc(s.chapter) + ", " + pages(s.page_start, s.page_end) + "</span></li>";
          }).join("");
          $("#answer-meta").textContent = "";
          $("#answer").hidden = false;
        }
      })
      .finally(function () { btn.disabled = false; });
  }

  // ---------- chapters & reader ----------
  var chaptersCache = null;
  function loadChapters() {
    var list = $("#chapter-list");
    if (chaptersCache) return render(chaptersCache);
    list.innerHTML = '<li class="muted"><span class="spinner"></span>Loading…</li>';
    api("/api/chapters").then(function (data) { chaptersCache = data; render(data); });
    function render(data) {
      list.innerHTML = data.map(function (c) {
        return '<li><a href="#/chapter/' + c.id + '"><span class="num">' + esc(c.number || "•") + "</span><span><strong>" + esc(c.title) +
          "</strong><small>" + pages(c.page_start, c.page_end) + " · " + c.sections + " sections</small></span></a></li>";
      }).join("");
    }
  }

  function loadChapter(id) {
    $("#chapter-title").textContent = "Loading…"; $("#section-list").innerHTML = "";
    api("/api/chapters/" + id).then(function (c) {
      $("#chapter-title").textContent = (c.number ? c.number + ". " : "") + c.title;
      $("#chapter-pages").textContent = "Pages " + c.page_start + "–" + c.page_end;
      $("#section-list").innerHTML = c.sections.map(function (s) {
        return '<li><a href="#/section/' + s.id + '">' + esc(s.title) + '</a> <span class="muted small">' + pages(s.page_start, s.page_end) + "</span></li>";
      }).join("");
    }).catch(function (e) { $("#chapter-title").textContent = e.message; });
  }

  function highlight(html) {
    var terms = (state.lastQuery || "").toLowerCase().split(/[^a-z0-9]+/).filter(function (t) { return t.length > 3; });
    terms.forEach(function (t) {
      // only highlight text outside tags
      html = html.replace(new RegExp("(^|>)([^<]*)", "g"), function (m, a, txt) {
        return a + txt.replace(new RegExp("\\b(" + t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\w*)", "gi"), "<mark>$1</mark>");
      });
    });
    return html;
  }

  // Guideline text as printed is broken into short lines. Re-flow ordinary text into paragraphs and bullet lists, but keep
  // tables (lines with wide gaps between columns: doses, frequencies, durations) exactly aligned in scrollable blocks.
  var BULLET = /^([•▪➢✓✔◆■●○⮚➢-]|\d{1,2}[.)]\s|[a-z][.)]\s|\(\w{1,3}\)\s)/;
  function renderDoc(text) {
    var lines = String(text || "").split(/\r?\n/), out = [], para = null, list = null, table = null;
    function flushPara() { if (para) { (list ? list : out).push(list ? "<li>" + esc(para) + "</li>" : "<p>" + esc(para) + "</p>"); para = null; } }
    function flushList() { flushPara(); if (list) { out.push("<ul class=\"doc-list\">" + list.join("") + "</ul>"); list = null; } }
    function flushTable() {
      if (!table) return;
      var indent = Math.min.apply(null, table.filter(function (l) { return l.trim(); }).map(function (l) { return l.match(/^\s*/)[0].length; }));
      out.push('<div class="tbl" tabindex="0" role="region" aria-label="Table"><pre>' + esc(table.map(function (l) { return l.slice(indent); }).join("\n")) + "</pre></div>");
      table = null;
    }
    lines.forEach(function (raw) {
      var t = raw.trim();
      var isTable = /\S\s{3,}\S/.test(t);
      if (isTable) { flushList(); table = table || []; table.push(raw); return; }
      if (table && t && /^\s{6,}\S/.test(raw) && raw.length > 20) { table.push(raw); return; } // indented continuation of a table cell
      flushTable();
      if (!t) { flushPara(); if (list && !para) { /* keep list open across a blank line */ } return; }
      var bullet = BULLET.test(t);
      if (bullet) {
        flushPara();
        if (!list) { flushList(); list = []; }
        para = t.replace(/^[•▪➢✓✔◆■●○⮚]\s*/, "");
        return;
      }
      if (/^[A-Z][A-Z0-9 ,&()/'’:;\-–]{3,}:?$/.test(t) && t.length < 80) { flushList(); out.push("<h3>" + esc(t) + "</h3>"); return; }
      if (para !== null) { para += (para.endsWith("-") ? "" : " ") + t; }
      else if (list && list.length && /^[a-z(]/.test(t)) {
        // a bullet's sentence continuing after a line break: put it back into that bullet
        var last = list.pop().replace(/^<li>|<\/li>$/g, "");
        var tmp = document.createElement("div"); tmp.innerHTML = last;
        para = tmp.textContent + " " + t;
      }
      else { if (list) flushList(); para = t; }
    });
    flushTable(); flushList();
    return out.join("");
  }

  var currentSection = null;
  function loadSection(id) {
    $("#section-title").textContent = "Loading…"; $("#section-text").textContent = "";
    api("/api/sections/" + id).then(function (s) {
      currentSection = s;
      $("#section-title").textContent = s.title;
      $("#section-pages").textContent = (s.chapter_number ? "Chapter " + s.chapter_number + ": " : "") + s.chapter + " · " + pages(s.page_start, s.page_end);
      $("#crumb-chapter").textContent = s.chapter; $("#crumb-chapter").href = "#/chapter/" + s.chapter_id;
      $("#section-text").innerHTML = highlight(renderDoc(s.text));
      setNav("#prev-section", s.prev ? "#/section/" + s.prev : null);
      setNav("#next-section", s.next ? "#/section/" + s.next : null);
    }).catch(function (e) { $("#section-title").textContent = e.message; });
  }

  function loadPage(n) {
    $("#page-title").textContent = "Page " + n; $("#page-text").textContent = "Loading…";
    api("/api/pages/" + n).then(function (p) {
      $("#page-chapter").textContent = p.chapter || "";
      $("#page-text").innerHTML = highlight(renderDoc(p.text));
    }).catch(function (e) { $("#page-text").textContent = e.message; });
    setNav("#prev-page", n > 1 ? "#/page/" + (n - 1) : null);
    setNav("#next-page", "#/page/" + (n + 1));
  }

  function setNav(sel, href) {
    var a = $(sel);
    if (href) { a.href = href; a.hidden = false; } else { a.hidden = true; }
  }

  // ---------- medicines ----------
  function loadMedicines(letter) {
    var box = $("#letters");
    if (!box.children.length) {
      box.innerHTML = "ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("").map(function (l) {
        return '<button type="button" data-letter="' + l + '" aria-pressed="false">' + l + "</button>";
      }).join("");
    }
    box.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.letter === letter)); });
    fetchMeds("letter=" + encodeURIComponent(letter));
  }
  function fetchMeds(query) {
    var list = $("#med-list");
    list.innerHTML = '<li class="muted"><span class="spinner"></span>Loading…</li>';
    api("/api/medicines?" + query).then(function (meds) {
      if (!meds.length) { list.innerHTML = '<li class="muted">No medicines found.</li>'; return; }
      list.innerHTML = meds.map(function (m) {
        var links = String(m.pages || "").split(/[,\s]+/).filter(Boolean).slice(0, 16).map(function (p) {
          return /^\d+$/.test(p) ? '<a href="#/page/' + p + '">' + p + "</a>" : "";
        }).join(" ");
        var eml = (m.eml || []).map(function (e) {
          return '<div class="eml"><div class="eml-where">' + esc(e.list) + " · " + esc(e.category) +
            ' · <a href="#/page/' + e.page + '">p. ' + e.page + '</a></div><pre class="eml-row">' + esc(e.header) + "\n" + esc(e.row) + "</pre></div>";
        }).join("");
        return '<li class="med"><details><summary><span class="med-name">' + esc(m.name) + "</span>" +
          (m.eml && m.eml.length ? '<span class="tag">On the list</span>' : "") + "</summary>" +
          (links ? '<p class="med-pages"><span class="muted">Mentioned on pages:</span> ' + links + "</p>" : "") +
          eml + "</details></li>";
      }).join("");
    });
  }

  // ---------- account ----------
  function refreshMe() {
    return api("/api/me").then(function (me) {
      $("#user-name").textContent = me.public ? "" : me.user;
      $("#stat-sections").textContent = me.sections.toLocaleString();
      $("#ask-remaining").textContent = me.ai_remaining + " AI questions left this hour";
    });
  }

  // ---------- wire up ----------
  function chips(el, items, onClick) {
    el.innerHTML = items.map(function (t) { return '<button type="button" class="chip">' + esc(t) + "</button>"; }).join("");
    el.querySelectorAll("button").forEach(function (b, i) { b.addEventListener("click", function () { onClick(items[i]); }); });
  }

  document.addEventListener("DOMContentLoaded", function () {
    chips($("#quick-topics"), QUICK_TOPICS, goSearch);
    chips($("#example-questions"), EXAMPLES, function (q) { $("#question").value = q; runAsk(); });
    $("#main-search").addEventListener("submit", function (e) { e.preventDefault(); goSearch($("#q").value); });
    $("#top-search").addEventListener("submit", function (e) { e.preventDefault(); goSearch($("#top-q").value); });
    $("#ask-form").addEventListener("submit", function (e) { e.preventDefault(); runAsk(); });
    $("#question").addEventListener("keydown", function (e) { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) runAsk(); });
    $("#ask-this").addEventListener("click", function () { window.location.hash = "#/ask?q=" + encodeURIComponent(state.lastQuery); });
    $("#ask-section").addEventListener("click", function () {
      if (!currentSection) return;
      $("#question").value = "Summarise the key points of '" + currentSection.title + "' (" + currentSection.chapter + ")";
      window.location.hash = "#/ask";
    });
    $("#text-size").addEventListener("click", function () {
      var on = this.getAttribute("aria-pressed") !== "true";
      this.setAttribute("aria-pressed", String(on));
      this.textContent = on ? "Normal text" : "Larger text";
      document.querySelectorAll(".doc-text").forEach(function (d) { d.classList.toggle("large", on); });
    });
    $("#letters").addEventListener("click", function (e) {
      var b = e.target.closest("button[data-letter]");
      if (b) { $("#med-q").value = ""; loadMedicines(b.dataset.letter); }
    });
    var t;
    $("#med-q").addEventListener("input", function () {
      clearTimeout(t);
      var v = this.value.trim();
      t = setTimeout(function () { if (v.length >= 2) fetchMeds("q=" + encodeURIComponent(v)); }, 250);
    });
    window.addEventListener("hashchange", route);
    refreshMe().catch(function () {});
    route();
  });
})();
