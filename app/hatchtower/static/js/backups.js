"use strict";
// Hatchtower – Backups: running backups, stored backup selection, job file browser, new job.

(function (H) {
  var tr = H.tr, paintBar = H.paintBar, toast = H.toast, postJson = H.postJson, fmtBytes = H.fmtBytes;

  // ---- Backups: laufende Backups mit Fortschritt ----------------------------------------
  function startBackups() {
    document.querySelectorAll("form[data-backup-download]").forEach(function (f) {
      f.addEventListener("submit", function () {
        toast(tr("Backup startet, der Download beginnt gleich. Den Fortschritt siehst du unter Backups."), true);
      });
    });
    var form = document.getElementById("backup-job-form");
    if (form) {
      var target = document.getElementById("job-target");
      var schedule = document.getElementById("job-schedule");
      var hint = document.getElementById("job-schedule-hint");
      var warn = document.getElementById("job-warn");
      var save = document.getElementById("job-save");
      var sync = function () {
        var download = target.value === "";
        schedule.querySelectorAll("input").forEach(function (i) { i.disabled = download; });
        hint.hidden = !download;
        var stop = form.querySelector('input[name="stop_mode"]:checked');
        warn.hidden = !stop || stop.value === "none";
        // saving without a stop only: a stopping game writes its save anyway
        if (save) save.hidden = !!stop && stop.value !== "none";
      };
      form.addEventListener("change", sync);
      sync();
    }
    var tform = document.getElementById("target-form");
    if (tform) {
      var syncKind = function () {
        var kind = tform.querySelector('input[name="kind"]:checked').value;
        tform.querySelectorAll("[data-kind]").forEach(function (el) {
          el.hidden = el.dataset.kind !== kind;
          el.querySelectorAll("input, select").forEach(function (i) { i.disabled = el.hidden; });
        });
        ["smb_host", "smb_share"].forEach(function (n) { tform.elements[n].required = kind === "smb"; });
      };
      tform.addEventListener("change", syncKind);
      syncKind();
    }
    var rform = document.getElementById("restore-form");
    if (rform) {
      var confirmBox = rform.querySelector("[data-restore-confirm]");
      var syncMode = function () {
        var over = rform.querySelector('input[name="mode"]:checked').value === "overwrite";
        confirmBox.hidden = !over;
        confirmBox.querySelector("input").required = over;
      };
      rform.addEventListener("change", syncMode);
      syncMode();
    }
    startRunSelection();
    startJobBrowser();
    var box = document.getElementById("backup-active");
    if (!box) return;
    // Ergebnismeldung nur einmal zeigen: „done“ aus der Adresse nehmen, damit Neuladen sie nicht wiederholt
    var params = new URLSearchParams(window.location.search);
    if (params.has("done")) {
      params.delete("done");
      var rest = params.toString();
      history.replaceState(null, "", window.location.pathname + (rest ? "?" + rest : "") + window.location.hash);
    }
    var list = document.getElementById("backup-active-list");
    var empty = document.getElementById("backup-active-empty");
    var known = [];
    function el(tag, cls, text) {
      var e = document.createElement(tag);
      if (cls) e.className = cls;
      if (text !== undefined) e.textContent = text;
      return e;
    }
    function render(active) {
      list.textContent = "";
      active.forEach(function (a) {
        var row = el("div", "backup-run");
        var head = el("div", "backup-run-head");
        var title = el("div", "backup-run-title");
        title.appendChild(el("strong", "", a.server));
        var kinds = { download: tr("Direktdownload"), restore: tr("Wiederherstellung"), verify: tr("Prüfung") };
        title.appendChild(el("span", "faint small", " · " + a.job + (kinds[a.kind] ? " · " + kinds[a.kind] : "")));
        head.appendChild(title);
        if (a.can_cancel && a.cancel_url) {
          var btn = el("button", "chip chip-sm chip-danger", tr("Abbrechen"));
          btn.type = "button";
          btn.dataset.cancel = a.cancel_url;
          btn.dataset.kind = a.kind;
          head.appendChild(btn);
        }
        row.appendChild(head);
        var bar = el("div", "bar backup-bar");
        var fill = el("div");
        bar.appendChild(fill);
        row.appendChild(bar);
        var withBar = ["copying", "uploading", "verifying"].indexOf(a.state) >= 0;
        paintBar(fill, withBar ? a.percent : 0);
        fill.classList.remove("warn", "crit");
        var info = a.phase;
        if (a.state === "copying" || a.state === "uploading") {
          info = a.percent + " % · " + fmtBytes(a.done) + " / " + fmtBytes(a.total) + " · " +
            tr("{n} von {m} Dateien", { n: a.files_done, m: a.files_total }) +
            (a.rate ? " · " + fmtBytes(a.rate, true) : "");
          if (a.throttled) info += " · " + tr("wartet kurz auf {panel} (Anfragen-Limit)");
        }
        row.appendChild(el("div", "faint small", info));
        list.appendChild(row);
      });
      empty.hidden = active.length > 0;
      // outside the jobs tab the box only shows while something runs
      if (box.hasAttribute("data-compact")) box.hidden = active.length === 0;
    }
    function tick() {
      fetch(box.dataset.status, { credentials: "same-origin", headers: { Accept: "application/json" } })
        .then(function (r) {
          if (r.status === 401) { window.location = "/login"; throw new Error("login"); }
          if (!r.ok) throw new Error("http");
          return r.json();
        })
        .then(function (data) {
          var now = data.active.map(function (a) { return String(a.id); });
          // Ein Lauf ist fertig geworden: Seite neu laden, damit Tabellen und „Zuletzt“ stimmen,
          // und oben melden, wie er ausgegangen ist
          var finished = known.filter(function (id) { return now.indexOf(id) < 0; });
          if (finished.length) {
            window.location = window.location.pathname + "?done=" + encodeURIComponent(finished.join(","));
            return;
          }
          known = now;
          render(data.active);
        })
        .catch(function () { /* nächster Versuch */ })
        .then(function () { setTimeout(tick, 2000); });
    }
    list.addEventListener("click", function (ev) {
      var btn = ev.target.closest("[data-cancel]");
      var question = btn && btn.dataset.kind === "restore"
        ? tr("Wiederherstellung abbrechen? Bis dahin zurückgespielte Dateien bleiben auf dem Server.")
        : tr("Dieses Backup abbrechen?");
      if (!btn || !window.confirm(question)) return;
      btn.disabled = true;
      postJson(btn.dataset.cancel, {})
        .then(function (d) { toast(d.message || tr("Wird abgebrochen …"), true); })
        .catch(function (e) { toast(e.message, false); btn.disabled = false; });
    });
    try {
      var initial = JSON.parse(document.getElementById("backup-active-data").textContent);
      known = initial.map(function (a) { return String(a.id); });
      render(initial);
    } catch (e) { /* leer */ }
    tick();
  }

  // ---- Backups: mehrere gespeicherte Backups auswählen (löschen, prüfen) -------------------
  function startRunSelection() {
    var form = document.getElementById("runs-form");
    if (!form) return;
    var boxes = document.querySelectorAll('input[name="run"][form="runs-form"]');
    var all = document.getElementById("runs-all");
    var count = document.getElementById("runs-count");
    var del = form.querySelector('button[value="delete"]');
    var verify = form.querySelector('button[value="verify"]');
    function update() {
      var n = 0, canDelete = true, canVerify = true;
      boxes.forEach(function (b) {
        b.closest("tr").classList.toggle("is-selected", b.checked);
        if (!b.checked) return;
        n++;
        if (b.dataset.canDelete !== "1") canDelete = false;
        if (b.dataset.canVerify !== "1") canVerify = false;
      });
      form.hidden = n === 0;
      count.textContent = n === 1 ? tr("1 Backup ausgewählt") : tr("{n} Backups ausgewählt", { n: n });
      // Eine Aktion geht nur, wenn sie für alle ausgewählten Backups erlaubt ist
      if (del) { del.disabled = !canDelete; del.title = canDelete ? "" : tr("Nicht für alle ausgewählten Backups möglich"); }
      if (verify) { verify.disabled = !canVerify; verify.title = canVerify ? "" : tr("Nicht für alle ausgewählten Backups möglich"); }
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
    document.getElementById("runs-clear").addEventListener("click", function () {
      boxes.forEach(function (b) { b.checked = false; });
      update();
    });
    form.addEventListener("submit", function (ev) {
      if (ev.submitter && ev.submitter.value === "delete" && !window.confirm(form.dataset.confirmDelete)) ev.preventDefault();
    });
    update();
  }

  // ---- Backup job: tick files and folders in the file browser ----------------------------
  function startJobBrowser() {
    var form = document.getElementById("job-browse-form");
    if (!form) return;
    var boxes = document.querySelectorAll('input[name="names"][form="job-browse-form"]');
    var all = document.getElementById("job-browse-all");
    var count = document.getElementById("job-browse-count");
    var add = document.getElementById("job-browse-add");
    function update() {
      var n = 0;
      boxes.forEach(function (b) {
        b.closest("tr").classList.toggle("is-selected", b.checked);
        if (b.checked) n++;
      });
      count.textContent = tr("{n} ausgewählt", { n: n });
      add.disabled = n === 0;
      if (all) {
        all.checked = n > 0 && n === boxes.length;
        all.indeterminate = n > 0 && n < boxes.length;
        all.disabled = boxes.length === 0;
      }
    }
    boxes.forEach(function (b) { b.addEventListener("change", update); });
    if (all) {
      all.addEventListener("change", function () {
        boxes.forEach(function (b) { b.checked = all.checked; });
        update();
      });
    }
    update();
  }

  // New backup job: "all servers" makes the server list and the scope choice moot
  function startBackupJobNew() {
    // schedule and number of backups only make sense with a target
    var target = document.querySelector("[data-job-target]");
    var stored = document.querySelector("[data-job-stored]");
    if (target && stored) {
      var syncTarget = function () {
        stored.hidden = !target.value;
        stored.disabled = !target.value;
      };
      target.addEventListener("change", syncTarget);
      syncTarget();
    }
    var all = document.querySelector("[data-job-all]");
    if (!all) return;
    var parts = document.querySelectorAll("[data-job-servers] input, [data-job-scope] input");
    function sync() { parts.forEach(function (el) { el.disabled = all.checked; }); }
    all.addEventListener("change", sync);
    sync();
  }


  H.startBackups = startBackups; H.startBackupJobNew = startBackupJobNew;
})(window.Hatchtower);
