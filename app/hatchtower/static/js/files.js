"use strict";
// Hatchtower – File manager: selection, search across folders, move dialog.

(function (H) {
  var tr = H.tr, toast = H.toast, postJson = H.postJson;

  // ---- Dateien: Mehrfachauswahl für ZIP-Download -----------------------------------
  function startFileSelection() {
    var form = document.getElementById("zip-form");
    if (!form) return;
    var boxes = document.querySelectorAll('input[name="names"][form="zip-form"]');
    var all = document.getElementById("select-all");
    var count = document.getElementById("selection-count");
    function update() {
      var n = 0;
      boxes.forEach(function (b) {
        b.closest("tr").classList.toggle("is-selected", b.checked);
        if (b.checked) n++;
      });
      form.hidden = n === 0;
      count.textContent = n === 1 ? tr("1 Eintrag ausgewählt") : tr("{n} Einträge ausgewählt", { n: n });
      if (all) {
        all.checked = n > 0 && n === boxes.length;
        all.indeterminate = n > 0 && n < boxes.length;
      }
    }
    boxes.forEach(function (b) { b.addEventListener("change", update); });
    if (all) {
      all.addEventListener("change", function () {
        boxes.forEach(function (b) { b.checked = all.checked; });
        update();
      });
    }
    document.getElementById("selection-clear").addEventListener("click", function () {
      boxes.forEach(function (b) { b.checked = false; });
      update();
    });
    var moveTarget = form.querySelector("[data-move-target]");
    startMoveDialog(form, boxes, moveTarget);
    form.addEventListener("submit", function (ev) {
      var by = ev.submitter;
      if (by && by.hasAttribute("data-move")) {
        if (!moveTarget.value) ev.preventDefault();
        return;
      }
      if (by && by.hasAttribute("data-delete-many")) {
        if (!window.confirm(form.dataset.confirmDelete)) ev.preventDefault();
        return;
      }
      if (by && by.hasAttribute("data-zip")) {
        toast(tr("ZIP wird erstellt, der Download startet gleich. Große Ordner brauchen etwas."), true);
      }
    });
    update();
  }

  // ---- Files: search across all folders (index on the server, see fileindex.py) ----------
  function startFileSearch() {
    var box = document.getElementById("file-search");
    if (!box) return;
    var input = box.querySelector("[data-search-input]");
    var status = box.querySelector("[data-search-status]");
    var list = box.querySelector("[data-search-results]");
    var reindex = box.querySelector("[data-search-reindex]");
    var base = box.dataset.base;
    var canDownload = box.hasAttribute("data-can-download");
    var ticket = 0, timer = null, poll = null, lastStatus = "";

    function folderUrl(dir) { return base + "?dir=" + encodeURIComponent(dir); }
    function showStatus(ix) {
      var text;
      if (ix.status === "running") text = tr("Index wird aufgebaut: {dirs} Ordner, {n} Einträge bisher. Gefundenes ist schon durchsuchbar.", { dirs: ix.dirs, n: ix.entries });
      else if (ix.status === "error") text = tr("Index unvollständig, das Einlesen wurde abgebrochen. „Neu einlesen“ versucht es noch einmal.");
      else if (ix.status === "done") text = tr("{n} Einträge in {dirs} Ordnern durchsuchbar · Stand {zeit}", { n: ix.entries, dirs: ix.dirs, zeit: ix.finished })
        + (ix.truncated ? " · " + tr("sehr großer Server, nicht alle Ordner erfasst") : "");
      else text = tr("Index wird vorbereitet …");
      status.textContent = text;
      reindex.disabled = ix.status === "running";
      // While the crawl runs, refresh status (and results) every few seconds
      var busy = ix.status === "running" || ix.status === "none";
      if (busy && !poll) poll = setInterval(function () { run(true); }, 4000);
      if (!busy && poll) { clearInterval(poll); poll = null; }
      lastStatus = ix.status;
    }
    function highlight(el, text, terms) {
      var lower = text.toLowerCase(), marks = [];
      terms.forEach(function (t) {
        if (/[*?]/.test(t)) return;
        var i = lower.indexOf(t);
        if (i >= 0) marks.push([i, i + t.length]);
      });
      marks.sort(function (a, b) { return a[0] - b[0]; });
      var pos = 0;
      marks.forEach(function (m) {
        if (m[0] < pos) return;
        el.appendChild(document.createTextNode(text.slice(pos, m[0])));
        var mk = document.createElement("mark");
        mk.textContent = text.slice(m[0], m[1]);
        el.appendChild(mk);
        pos = m[1];
      });
      el.appendChild(document.createTextNode(text.slice(pos)));
    }
    function draw(data, q) {
      list.textContent = "";
      if (!q) { list.hidden = true; return; }
      list.hidden = false;
      var terms = q.toLowerCase().split(/\s+/).filter(Boolean);
      if (!data.results.length) {
        var none = document.createElement("li");
        none.className = "faint small";
        none.textContent = lastStatus === "running" ? tr("Noch nichts gefunden – der Index wird noch aufgebaut.") : tr("Nichts gefunden.");
        list.appendChild(none);
        return;
      }
      data.results.forEach(function (r) {
        var li = document.createElement("li");
        li.className = r.is_dir ? "is-dir" : "is-file";
        var a = document.createElement("a");
        a.className = "file-search-name";
        a.href = r.is_dir ? folderUrl(r.path) : r.editable ? base + "/edit?file=" + encodeURIComponent(r.path) : folderUrl(r.dir);
        highlight(a, r.name + (r.is_dir ? "/" : ""), terms);
        li.appendChild(a);
        var where = document.createElement("a");
        where.className = "file-search-path faint small";
        where.href = folderUrl(r.dir);
        where.title = tr("Ordner öffnen");
        where.textContent = r.dir;
        li.appendChild(where);
        var meta = document.createElement("span");
        meta.className = "file-search-meta faint small";
        meta.textContent = r.is_dir ? tr("Ordner") : r.size;
        li.appendChild(meta);
        if (!r.is_dir && canDownload) {
          var dl = document.createElement("a");
          dl.className = "chip chip-sm";
          dl.href = base + "/download?file=" + encodeURIComponent(r.path);
          dl.textContent = tr("Herunterladen");
          li.appendChild(dl);
        }
        list.appendChild(li);
      });
      if (data.more) {
        var more = document.createElement("li");
        more.className = "faint small";
        more.textContent = tr("Weitere Treffer – Suche genauer eingrenzen.");
        list.appendChild(more);
      }
    }
    function run(quiet) {
      var q = input.value.trim();
      var mine = ++ticket;
      fetch(box.dataset.search + "?q=" + encodeURIComponent(q), { credentials: "same-origin", headers: { Accept: "application/json" } })
        .then(function (r) {
          if (r.status === 401) { window.location = "/login"; throw new Error("login"); }
          return r.json().then(function (d) { if (!r.ok) throw new Error(d.error || tr("Fehler {code}", { code: r.status })); return d; });
        })
        .then(function (data) {
          if (mine !== ticket) return;
          showStatus(data.index);
          draw(data, q);
        })
        .catch(function (err) { if (!quiet && err.message !== "login") status.textContent = err.message; });
    }
    input.addEventListener("input", function () {
      clearTimeout(timer);
      timer = setTimeout(run, 180);
    });
    input.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") { input.value = ""; run(true); }
      if (ev.key === "Enter") {
        ev.preventDefault();
        var first = list.querySelector("a.file-search-name");
        if (first) window.location = first.href;
      }
    });
    reindex.addEventListener("click", function () {
      reindex.disabled = true;
      postJson(box.dataset.reindex, {})
        .then(function (data) { showStatus(data.index); run(true); })
        .catch(function (err) { reindex.disabled = false; if (err.message !== "login") toast(err.message, false); });
    });
    run(true);   // shows the index state and starts building it when there is none yet
  }

  // ---- Datei-Explorer: Zielordner zum Verschieben per Klick wählen -----------------------
  function startMoveDialog(form, boxes, target) {
    var dlg = document.getElementById("move-dialog");
    var open = form.querySelector("[data-move-open]");
    var submit = form.querySelector("[data-move]");
    if (!dlg || !open || !submit || typeof dlg.showModal !== "function") return;
    var list = dlg.querySelector("[data-move-list]");
    var crumbs = dlg.querySelector("[data-move-crumbs]");
    var what = dlg.querySelector("[data-move-what]");
    var fresh = dlg.querySelector("[data-move-new]");
    var confirmBtn = dlg.querySelector("[data-move-confirm]");
    var destText = dlg.querySelector("[data-move-dest]");
    var here = dlg.dataset.dir;              // Ordner, in dem die Auswahl liegt
    var current = here;
    var selected = [];                       // volle Pfade der ausgewählten Einträge
    var loading = 0;

    function join(dir, name) { return (dir === "/" ? "" : dir) + "/" + name; }
    function parentOf(dir) { var i = dir.lastIndexOf("/"); return i <= 0 ? "/" : dir.slice(0, i); }
    function insideSelection(path) {
      return selected.some(function (s) { return path === s || path.indexOf(s + "/") === 0; });
    }
    function destination() {
      var name = fresh.value.trim();
      return name ? join(current, name) : current;
    }
    function updateConfirm() {
      var name = fresh.value.trim();
      var bad = name && (name === "." || name === ".." || /[\/]/.test(name));
      var dest = destination();
      confirmBtn.disabled = Boolean(bad) || dest === here || insideSelection(dest);
      destText.textContent = dest === here ? tr("Die Auswahl liegt schon in diesem Ordner")
        : bad ? tr("Ungültiger Ordnername") : tr("Ziel: {pfad}", { pfad: dest });
      destText.classList.toggle("faint", dest === here || Boolean(bad));
    }
    function item(label, cls, onClick, disabled) {
      var li = document.createElement("li");
      var b = document.createElement("button");
      b.type = "button";
      b.className = "move-item " + cls;
      b.textContent = label;
      b.disabled = Boolean(disabled);
      if (!disabled) b.addEventListener("click", onClick);
      li.appendChild(b);
      list.appendChild(li);
      return b;
    }
    function drawCrumbs() {
      crumbs.textContent = "";
      var parts = current.split("/").filter(Boolean);
      var path = "";
      var root = document.createElement("button");
      root.type = "button";
      root.textContent = tr("Hauptordner");
      root.addEventListener("click", function () { go("/"); });
      crumbs.appendChild(root);
      parts.forEach(function (p) {
        path += "/" + p;
        var sep = document.createElement("span");
        sep.textContent = "/";
        crumbs.appendChild(sep);
        var b = document.createElement("button");
        b.type = "button";
        b.textContent = p;
        var to = path;
        b.addEventListener("click", function () { go(to); });
        crumbs.appendChild(b);
      });
    }
    function go(dir) {
      current = dir;
      var ticket = ++loading;
      drawCrumbs();
      updateConfirm();
      list.textContent = "";
      var wait = document.createElement("li");
      wait.className = "faint small";
      wait.textContent = tr("Lädt …");
      list.appendChild(wait);
      fetch(dlg.dataset.folders + "?dir=" + encodeURIComponent(dir), { credentials: "same-origin", headers: { Accept: "application/json" } })
        .then(function (r) {
          if (r.status === 401) { window.location = "/login"; throw new Error("login"); }
          return r.json().then(function (d) { if (!r.ok) throw new Error(d.error || tr("Fehler {code}", { code: r.status })); return d; });
        })
        .then(function (data) {
          if (ticket !== loading) return;
          list.textContent = "";
          if (dir !== "/") item(tr("Übergeordneter Ordner"), "move-up", function () { go(parentOf(dir)); });
          data.folders.forEach(function (name) {
            var path = join(dir, name);
            var mine = insideSelection(path);
            var b = item(name, "move-folder", function () { go(path); }, mine);
            if (mine) b.title = tr("Ausgewählt – kann nicht Ziel sein");
          });
          if (!data.folders.length) {
            var none = document.createElement("li");
            none.className = "faint small";
            none.textContent = tr("Keine Unterordner");
            list.appendChild(none);
          }
        })
        .catch(function (e) {
          if (ticket !== loading) return;
          list.textContent = "";
          var err = document.createElement("li");
          err.className = "bad small";
          err.textContent = e.message;
          list.appendChild(err);
        });
    }
    open.addEventListener("click", function () {
      selected = [];
      boxes.forEach(function (b) { if (b.checked) selected.push(join(here, b.value)); });
      if (!selected.length) return;
      what.textContent = selected.length === 1
        ? tr("„{name}“ verschieben – Zielordner anklicken, dann bestätigen.", { name: selected[0].split("/").pop() })
        : tr("{n} Einträge verschieben – Zielordner anklicken, dann bestätigen.", { n: selected.length });
      fresh.value = "";
      dlg.showModal();
      go(here);
    });
    fresh.addEventListener("input", updateConfirm);
    fresh.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter") { ev.preventDefault(); if (!confirmBtn.disabled) confirmBtn.click(); }
    });
    dlg.querySelector("[data-move-cancel]").addEventListener("click", function () { dlg.close(); });
    confirmBtn.addEventListener("click", function () {
      target.value = destination();
      dlg.close();
      if (form.requestSubmit) form.requestSubmit(submit); else submit.click();
    });
  }


  H.startFileSelection = startFileSelection; H.startFileSearch = startFileSearch;
})(window.Hatchtower);
