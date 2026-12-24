"use strict";
// Hatchtower – Owner pages: permissions, groups, status page passwords, updates, user search, setup.

(function (H) {
  var tr = H.tr;

  // ---- Rechte: Abhängigkeiten ------------------------------------------------
  // Wer X anhakt, bekommt die nötigen Rechte automatisch dazu; wer Y entfernt, verliert alles, was Y braucht.
  function bindDeps(container, deps, labels, note, onChange) {
    var dependents = {};
    Object.keys(deps).forEach(function (key) {
      deps[key].forEach(function (d) { (dependents[d] = dependents[d] || []).push(key); });
    });
    function box(key) { return container.querySelector('input[data-key="' + key + '"]'); }
    function setOn(key, changed) {
      var cb = box(key);
      if (!cb) return;
      if (!cb.checked) { cb.checked = true; changed.push(labels[key]); }
      (deps[key] || []).forEach(function (d) { setOn(d, changed); });
    }
    function setOff(key, changed) {
      var cb = box(key);
      if (!cb) return;
      if (cb.checked) { cb.checked = false; changed.push(labels[key]); }
      (dependents[key] || []).forEach(function (d) { setOff(d, changed); });
    }
    container.addEventListener("change", function (ev) {
      var cb = ev.target;
      if (!cb.matches("input[data-key]")) return;
      var changed = [];
      if (cb.checked) (deps[cb.dataset.key] || []).forEach(function (d) { setOn(d, changed); });
      else (dependents[cb.dataset.key] || []).forEach(function (d) { setOff(d, changed); });
      if (note) {
        note.textContent = changed.length
          ? tr(cb.checked ? "Automatisch mitgesetzt: {list} (gebraucht für „{name}“)." : "Automatisch mitentfernt: {list} (braucht „{name}“).",
               { list: changed.join(", "), name: labels[cb.dataset.key] })
          : "";
      }
      if (onChange) onChange();
    });
  }

  function chipsFor(keys, labels, order) {
    var frag = document.createDocumentFragment();
    order.forEach(function (k) {
      if (keys.indexOf(k) === -1) return;
      var s = document.createElement("span");
      s.className = "pchip";
      s.textContent = labels[k];
      frag.appendChild(s);
    });
    return frag;
  }

  // ---- Rechte eines Benutzers ---------------------------------------------------
  function startPermissions() {
    var form = document.getElementById("perm-form");
    if (!form) return;
    var deps = JSON.parse(form.dataset.deps);
    var labels = JSON.parse(form.dataset.labels);
    var groups = JSON.parse(form.dataset.groups);
    // Reihenfolge wie in der Rechteliste (tojson sortiert die Schlüssel alphabetisch)
    var order = form.dataset.order ? JSON.parse(form.dataset.order) : Object.keys(labels);
    var user = form.dataset.user;
    var note = document.getElementById("dep-note");
    var summaryBox = document.getElementById("summary-box");
    var rows = form.querySelectorAll(".access-row");

    var defaultSel = document.getElementById("default-group");
    var defaultWarn = document.getElementById("default-warn");

    function rowKeys(row) {
      var mode = row.querySelector("[data-mode]").value;
      if (mode === "auto") return defaultSel && defaultSel.value ? (groups[defaultSel.value] || []) : [];
      if (mode.indexOf("g:") === 0) return groups[mode.slice(2)] || [];
      if (mode === "custom") {
        return Array.prototype.filter.call(row.querySelectorAll("input[data-key]"), function (c) { return c.checked; })
          .map(function (c) { return c.dataset.key; });
      }
      return [];
    }

    function refresh() {
      var parts = [];
      rows.forEach(function (row) {
        var mode = row.querySelector("[data-mode]").value;
        var custom = row.querySelector("[data-custom]");
        custom.hidden = mode !== "custom";
        var keys = rowKeys(row);
        var chips = row.querySelector("[data-chips]");
        chips.textContent = "";
        if (keys.indexOf("server.view") === -1) {
          var none = document.createElement("span");
          none.className = "faint small";
          none.textContent = mode === "custom" ? tr("Ohne „Sehen“ bleibt der Server unsichtbar") : tr("unsichtbar");
          chips.appendChild(none);
          row.classList.add("is-off");
        } else {
          chips.appendChild(chipsFor(keys, labels, order));
          row.classList.remove("is-off");
          var sel = row.querySelector("[data-mode]");
          var how = sel.options[sel.selectedIndex].text;
          if (mode === "auto") how = defaultSel.options[defaultSel.selectedIndex].text;
          how = how.indexOf(":") > 0 ? how.replace(/^[^:]+:\s*/, "") : how.replace(" …", "");
          parts.push(row.dataset.name + " (" + how + ")");
        }
      });
      summaryBox.textContent = parts.length
        ? tr("{user} sieht {n} von {total} Servern: {list}.", { user: user, n: parts.length, total: rows.length, list: parts.join(", ") })
        : tr("{user} sieht noch keinen Server.", { user: user });
    }

    rows.forEach(function (row) {
      bindDeps(row.querySelector("[data-custom]"), deps, labels, note, refresh);
      row.querySelector("[data-mode]").addEventListener("change", function () { note.textContent = ""; refresh(); });
    });

    if (defaultSel) {
      var syncDefault = function () {
        var opt = defaultSel.options[defaultSel.selectedIndex];
        if (defaultWarn) defaultWarn.hidden = !(opt && opt.dataset.write === "1");
        refresh();
      };
      defaultSel.addEventListener("change", syncDefault);
      syncDefault();
    }

    var bulk = document.getElementById("bulk-apply");
    if (bulk) {
      bulk.addEventListener("click", function () {
        var value = document.getElementById("bulk-mode").value;
        if (!value) return;
        rows.forEach(function (row) { row.querySelector("[data-mode]").value = value; });
        refresh();
        changed();
      });
    }
    refresh();

    // Unsaved changes: keep the button in sight and ask before leaving the page
    var dirty = false;
    function changed() { dirty = true; form.classList.add("is-dirty"); }
    form.addEventListener("change", changed);
    form.addEventListener("submit", function () { dirty = false; });
    window.addEventListener("beforeunload", function (ev) {
      if (!dirty) return;
      ev.preventDefault();
      ev.returnValue = "";
    });
  }

  // ---- RAM and disk in MiB: show the same amount in GB ------------------------------
  function startSizeHints() {
    document.querySelectorAll("[data-mib-for]").forEach(function (out) {
      var input = out.closest("label").querySelector("input");
      function show() {
        var n = Number(input.value);
        out.textContent = n > 0 ? "= " + H.dec(Math.round(n / 102.4) / 10) + " GB · " : "";
      }
      input.addEventListener("input", show);
      show();
    });
  }

  // ---- Gruppen-Editor --------------------------------------------------------------
  function startGroupEditor() {
    var form = document.querySelector("form.perm-set");
    if (!form) return;
    bindDeps(form, JSON.parse(form.dataset.deps), JSON.parse(form.dataset.labels), form.querySelector(".dep-note"));
  }
  // ---- Passwörter auf der Statusseite: zusätzliche Rückfrage beim Einschalten ---------------
  function startPasswordOptIn() {
    var box = document.querySelector('input[name="field__password"]');
    if (!box) return;
    box.addEventListener("change", function () {
      if (box.checked && !window.confirm(tr("Passwörter werden für jeden im Internet sichtbar, der die Statusseite aufruft. Wirklich einschalten?"))) {
        box.checked = false;
      }
    });
  }

  // ---- Update aus der Oberfläche: Fortschritt verfolgen ------------------------------------
  function startUpdateProgress() {
    var box = document.getElementById("update-progress");
    if (!box) return;
    var statusEl = document.getElementById("update-status");
    var logEl = document.getElementById("update-log");
    var doneBtn = document.getElementById("update-done");
    var oldVersion = box.dataset.version;
    var sawRestart = false, finished = false, started = Date.now();
    function show(text, cls) {
      statusEl.textContent = text;
      statusEl.className = "update-status" + (cls ? " " + cls : "");
    }
    function finish(text, cls) {
      finished = true;
      var banner = document.getElementById(cls === "ok" ? "update-success" : "update-failed");
      if (banner) {
        // deutliche Meldung statt Statuszeile; bei Erfolg das Protokoll einklappen
        document.getElementById(cls === "ok" ? "update-success-text" : "update-failed-text").textContent = text;
        banner.hidden = false;
        statusEl.hidden = true;
        document.getElementById("update-hint").hidden = true;
        document.getElementById("update-heading").textContent =
          cls === "ok" ? tr("Update abgeschlossen") : tr("Update nicht abgeschlossen");
        if (cls === "ok") document.getElementById("update-log-box").open = false;
      } else {
        show(text, cls);
      }
      doneBtn.hidden = false;
    }
    function tick() {
      if (finished) return;
      fetch(box.dataset.status, { credentials: "same-origin", headers: { Accept: "application/json" } })
        .then(function (r) {
          if (r.status === 401) { window.location = "/login"; throw new Error("login"); }
          if (!r.ok) throw new Error("http");
          return r.json();
        })
        .then(function (s) {
          if (s.log) { logEl.textContent = s.log; logEl.scrollTop = logEl.scrollHeight; }
          if (s.state === "failed") {
            finish(tr("Hatchtower läuft weiter mit der bisherigen Version – Details siehe Protokoll."), "bad");
          } else if (s.state === "interrupted") {
            finish(tr("Das Update wurde unterbrochen (z. B. durch einen Neustart). Hatchtower läuft mit Version {v} – Details siehe Protokoll.", { v: s.running_version }), "bad");
          } else if (s.state === "done" && s.running_version !== oldVersion) {
            finish(tr("Hatchtower läuft jetzt mit Version {v}.", { v: s.running_version }), "ok");
          } else if (s.state === "done" && sawRestart) {
            finish(tr("Hatchtower läuft mit Version {v}.", { v: s.running_version }), "ok");
          } else if (s.state === "requested") {
            show(tr("Update angefordert – startet in wenigen Sekunden …"));
          } else {
            show(tr("Update läuft …"));
          }
        })
        .catch(function (e) {
          if (e.message === "login") return;
          sawRestart = true;
          show(tr("Hatchtower startet neu …"));
        })
        .then(function () {
          if (!finished && Date.now() - started > 20 * 60 * 1000) {
            finish(tr("Das dauert ungewöhnlich lange. Bitte auf dem Server prüfen: journalctl -u hatchtower-update"), "bad");
          }
          if (!finished) setTimeout(tick, 3000);
        });
    }
    tick();
  }

  // ---- Benutzerliste: Suche über Name, E-Mail-Adresse und Notiz ---------------------------
  function startUserFilter() {
    var input = document.getElementById("user-filter");
    if (!input) return;
    var empty = document.getElementById("user-filter-empty");
    input.addEventListener("input", function () {
      var q = input.value.trim().toLowerCase();
      var any = false;
      document.querySelectorAll("[data-user-section]").forEach(function (sec) {
        var shown = 0;
        sec.querySelectorAll("[data-user-row]").forEach(function (row) {
          var hit = !q || row.dataset.userRow.indexOf(q) !== -1;
          row.classList.toggle("filtered-out", !hit);
          if (hit) shown++;
        });
        sec.classList.toggle("filtered-out", shown === 0);
        if (shown) any = true;
      });
      if (empty) empty.hidden = any;
    });
  }

  // ---- Einrichtung: Panel-Auswahl ------------------------------------------------
  // Zeigt zur gewählten Panel-Art die passende Anleitung und Beschriftung des Key-Felds.
  var SINGLE_KEY_PANELS = ["calagopus"];
  function startPanelChoice() {
    document.querySelectorAll("[data-panel-form]").forEach(function (form) {
      function update() {
        var picked = form.querySelector("[data-panel-choice]:checked");
        if (!picked) return;
        var single = SINGLE_KEY_PANELS.indexOf(picked.value) >= 0;
        form.querySelectorAll("[data-panel-howto]").forEach(function (el) { el.hidden = el.dataset.panelHowto !== picked.value; });
        form.querySelectorAll("[data-panel-label]").forEach(function (el) { el.hidden = (el.dataset.panelLabel === "single") !== single; });
      }
      form.querySelectorAll("[data-panel-choice]").forEach(function (r) { r.addEventListener("change", update); });
      update();
      // "Open this page in the panel": appears as soon as the address is typed in
      var url = form.querySelector("[name=panel_url]");
      function links() {
        var base = url.value.trim().replace(/^(https?:\/\/[^\/]+).*$/, "$1");
        form.querySelectorAll("[data-panel-path]").forEach(function (a) {
          a.hidden = !/^https?:\/\/[^\/\s]+$/.test(base);
          if (!a.hidden) a.href = base + a.dataset.panelPath;
        });
      }
      if (url) { url.addEventListener("input", links); links(); }
    });
  }


  H.startPermissions = startPermissions; H.startSizeHints = startSizeHints; H.startGroupEditor = startGroupEditor; H.startPasswordOptIn = startPasswordOptIn; H.startUpdateProgress = startUpdateProgress; H.startUserFilter = startUserFilter; H.startPanelChoice = startPanelChoice;
})(window.Hatchtower);
