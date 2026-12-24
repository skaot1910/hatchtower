"use strict";
// Hatchtower – Page frame: copy and confirm, phone menu, tabs, theme, account menu, view toggles, app install.

(function (H) {
  var tr = H.tr;

  // ---- Kopieren -------------------------------------------------------------
  // Values (.copyable) are copied by clicking them or the button next to them; data-copy-button may carry its own text
  function copyText(text, done) {
    function fallback() {               // plain http (typical at home): no clipboard API
      var area = document.createElement("textarea");
      var focused = document.activeElement;
      area.value = text;
      area.setAttribute("readonly", "");
      area.className = "copy-area";
      document.body.appendChild(area);
      area.select();
      area.setSelectionRange(0, text.length);
      var ok = false;
      try { ok = document.execCommand("copy"); } catch (e) { /* not allowed: the message below says so */ }
      area.remove();
      if (focused && focused.focus) focused.focus({ preventScroll: true });
      done(ok);
    }
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(function () { done(true); }, fallback);
    } else fallback();
  }
  document.addEventListener("click", function (ev) {
    var btn = ev.target.closest("[data-copy-button]");
    var el = btn ? btn.parentNode.querySelector(".copyable") : ev.target.closest(".copyable");
    if (!btn && !el) return;
    var text = (btn && btn.dataset.copyButton) || (el && (el.dataset.copy || el.textContent.trim()));
    if (!text || text === "–") return;
    copyText(text, function (ok) {
      H.toast(ok ? tr("Kopiert: {text}", { text: text.length > 60 ? text.slice(0, 60) + "…" : text })
                 : tr("Kopieren hat nicht geklappt. Markiere den Text und kopiere ihn von Hand."), ok);
      if (!ok || !el) return;
      el.classList.add("copied");
      setTimeout(function () { el.classList.remove("copied"); }, 900);
    });
  });

  // ---- Entries survive an error -----------------------------------------------
  // A refused form comes back as a fresh page with a red message (err=). Until then its entries wait in this tab's
  // sessionStorage; passwords, keys, files and hidden fields are never kept. Runs before the other start functions,
  // so they see the restored values.
  var KEPT = "hatchtower.form";
  function sameForms(action) {
    return Array.prototype.filter.call(document.forms, function (f) { return f.getAttribute("action") === action; });
  }
  function keepable(el) {
    return el.name && !/pass|key|secret|token|csrf/i.test(el.name)
      && ["hidden", "password", "file", "submit", "button", "fieldset"].indexOf(el.type) < 0;
  }
  function restoreForm(form, fields) {
    var seen = {};
    fields.forEach(function (x) {
      var same = Array.prototype.filter.call(form.elements, function (el) { return keepable(el) && el.name === x.n && el.type === x.t; });
      if (x.t === "checkbox" || x.t === "radio") {
        same.forEach(function (el) { if (el.value === x.v) el.checked = x.c; });
      } else {
        var i = seen[x.n] = (seen[x.n] === undefined ? 0 : seen[x.n] + 1);
        if (same[i]) same[i].value = x.v;
      }
    });
    for (var box = form.closest("details"); box; box = box.parentNode.closest("details")) box.open = true;
  }

  // First account: the server keeps the browser's time zone as the default (fresh containers run in UTC)
  function startBrowserTimezone() {
    var field = document.querySelector("[data-browser-timezone]");
    if (!field) return;
    try { field.value = Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch (e) { /* stays empty */ }
  }

  function startFormMemory() {
    var kept = null;
    try { kept = JSON.parse(sessionStorage.getItem(KEPT)); sessionStorage.removeItem(KEPT); } catch (e) { /* no storage: nothing kept */ }
    if (kept && document.querySelector("[data-flash-error]")) {
      var form = sameForms(kept.action)[kept.index];
      if (form) restoreForm(form, kept.fields);
    }
    document.addEventListener("submit", function (ev) {
      var f = ev.target;
      var action = f.getAttribute("action");
      if (ev.defaultPrevented || f.getAttribute("method") !== "post" || !f.querySelector("input[name=csrf]")) return;
      var fields = Array.prototype.filter.call(f.elements, function (el) { return keepable(el) && !el.disabled; })
        .map(function (el) { return { n: el.name, t: el.type, v: el.value, c: !!el.checked }; });
      if (!fields.length) return;
      try { sessionStorage.setItem(KEPT, JSON.stringify({ action: action, index: sameForms(action).indexOf(f), fields: fields })); }
      catch (e) { /* storage off or full: the form is empty after an error, as before */ }
    });
  }

  // ---- Glossary "?": only one open, closes with Esc or a click elsewhere ---------
  function startGlossary() {
    function close(except) {
      document.querySelectorAll("details.glossary[open]").forEach(function (d) { if (d !== except) d.open = false; });
    }
    document.addEventListener("click", function (ev) { close(ev.target.closest("details.glossary")); });
    document.addEventListener("keydown", function (ev) {
      var open = ev.key === "Escape" && document.querySelector("details.glossary[open]");
      if (!open) return;
      open.open = false;
      open.querySelector("summary").focus();
    });
  }

  // ---- Bestätigungen --------------------------------------------------------
  document.addEventListener("submit", function (ev) {
    var msg = ev.target.dataset.confirm;
    if (msg && !window.confirm(msg)) ev.preventDefault();
  });

  // ---- Handy im Modus "Desktop-Website" erkennen ----------------------------------------
  // Dann ignoriert der Browser die Handy-Ansicht und verkleinert die ganze Seite.
  // Abstellen lässt sich das nur im Browser-Menü, deshalb ein deutlicher Hinweis.
  function checkDesktopMode() {
    var touch = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
    var phone = Math.min(screen.width, screen.height) <= 540;
    if (!touch || !phone || window.innerWidth <= 900) return;
    var main = document.querySelector("main.container");
    if (!main) return;
    var box = document.createElement("div");
    box.className = "desktop-mode-hint";
    box.setAttribute("role", "alert");
    // Texte stammen aus dem eigenen Übersetzungskatalog, nicht aus Eingaben
    box.innerHTML = tr("<strong>Dein Browser zeigt die Desktop-Version.</strong> Deshalb ist alles so klein.") + " " +
      tr("Öffne das Browser-Menü (⋮ oben rechts) und entferne den Haken bei <strong>„Desktop-Website“</strong>.") + " " +
      tr("Danach passt sich die Seite deinem Handy an.");
    main.insertBefore(box, main.firstChild);
  }

  // ---- Menü auf dem Handy ------------------------------------------------------------
  function startMenu() {
    var btn = document.getElementById("menu-toggle");
    var menu = document.getElementById("topbar-menu");
    if (!btn || !menu) return;
    var bar = btn.closest(".sidebar-top");
    function set(open) {
      // the menu starts right below the top bar, whose height depends on the community name
      if (open && bar) document.documentElement.style.setProperty("--menu-top", Math.round(bar.getBoundingClientRect().bottom) + "px");
      document.documentElement.classList.toggle("menu-open", open);
      menu.classList.toggle("open", open);
      btn.setAttribute("aria-expanded", String(open));
      btn.setAttribute("aria-label", open ? tr("Menü schließen") : tr("Menü öffnen"));
    }
    btn.addEventListener("click", function () { set(!menu.classList.contains("open")); });
    document.addEventListener("keydown", function (ev) { if (ev.key === "Escape") set(false); });
    document.addEventListener("click", function (ev) {
      if (menu.classList.contains("open") && !menu.contains(ev.target) && !btn.contains(ev.target)) set(false);
    });
  }

  // ---- Serverseite: Reiter statt einer langen Seite ----------------------------------
  function startServerTabs() {
    var nav = document.getElementById("server-tabs");
    if (!nav) return;
    var links = nav.querySelectorAll("[data-tab-link]");
    var panels = document.querySelectorAll("[data-tab]");
    var keys = [];
    links.forEach(function (a) { keys.push(a.dataset.tabLink); });
    function keyFor(hash) {
      var id = (hash || "").replace(/^#/, "");
      if (keys.indexOf(id) >= 0 || id && document.querySelector('[data-tab="' + CSS.escape(id) + '"]')) return id;
      var el = id && document.getElementById(id);
      var panel = el && el.closest("[data-tab]");
      return panel ? panel.dataset.tab : keys[0];
    }
    function show(key) {
      links.forEach(function (a) {
        var on = a.dataset.tabLink === key || key === "log-archiv" && a.dataset.tabLink === "konsole";
        a.classList.toggle("active", on);
        if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
      });
      panels.forEach(function (p) { p.hidden = p.dataset.tab !== key; });
      // Diagramme und Konsole brauchen nach dem Einblenden ihre echte Größe
      window.dispatchEvent(new Event("resize"));
      var con = document.getElementById("console");
      if (key === "konsole" && con) con.scrollTop = con.scrollHeight;
    }
    links.forEach(function (a) {
      a.addEventListener("click", function (ev) {
        ev.preventDefault();
        history.replaceState(null, "", "#" + a.dataset.tabLink);
        show(a.dataset.tabLink);
      });
    });
    window.addEventListener("hashchange", function () { show(keyFor(location.hash)); });
    nav.hidden = false;
    show(keyFor(location.hash));
  }

  // ---- Tab bars scroll sideways on phones: start with the current tab in view -------------
  function startSubnav() {
    document.querySelectorAll(".subnav").forEach(function (nav) {
      var tab = nav.querySelector(".active");
      if (tab && nav.scrollWidth > nav.clientWidth) nav.scrollLeft = tab.offsetLeft - nav.offsetLeft - (nav.clientWidth - tab.offsetWidth) / 2;
    });
  }

  // ---- Folded sections (<details id>) open when a link leads to them ----------------------
  function startFolds() {
    function open() {
      var el = location.hash.length > 1 && document.getElementById(location.hash.slice(1));
      var fold = el && el.closest("details");
      if (!fold) return;
      for (var box = fold; box; box = box.parentNode.closest("details")) box.open = true;
      el.scrollIntoView();
    }
    window.addEventListener("hashchange", open);
    document.addEventListener("click", function (ev) {        // the same link twice changes no hash
      var a = ev.target.closest('a[href^="#"]');
      if (a && a.hash === location.hash) open();
    });
    open();
  }

  // ---- Server page: the "Spieler" tab reloads itself while it is visible ------------------
  function startPresenceTab() {
    var box = document.querySelector("[data-presence]");
    if (!box) return;
    function reload() {
      if (box.hidden || document.hidden) return;
      fetch(box.dataset.presence, { credentials: "same-origin", headers: { Accept: "text/html" } })
        .then(function (r) { return r.ok ? r.text() : null; })
        .then(function (html) {
          if (html === null) return;
          var open = box.querySelector("details.presence-details[open]") !== null;   // keep it open across reloads
          box.innerHTML = html;
          var details = box.querySelector("details.presence-details");
          if (details && open) details.open = true;
        })
        .catch(function () { /* next try in a few seconds */ });
    }
    setInterval(reload, 10000);
  }

  // ---- Theme switch (dark/light): applied at once, saved in the background ----------------
  function startThemeSwitch() {
    document.querySelectorAll(".theme-switch a[data-theme-key]").forEach(function (a) {
      a.addEventListener("click", function (ev) {
        if (ev.button !== 0 || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
        ev.preventDefault();
        var key = a.dataset.themeKey;
        document.documentElement.setAttribute("data-theme", key);
        var bar = document.querySelector('meta[name="theme-color"]');
        if (bar) bar.setAttribute("content", key === "hell" ? "#efebe9" : "#141215");
        var scheme = document.querySelector('meta[name="color-scheme"]');
        if (scheme) scheme.setAttribute("content", key === "hell" ? "light" : "dark");
        document.querySelectorAll(".theme-switch a[data-theme-key]").forEach(function (o) {
          var on = o.dataset.themeKey === key;
          o.classList.toggle("is-current", on);
          if (on) o.setAttribute("aria-current", "true"); else o.removeAttribute("aria-current");
        });
        window.dispatchEvent(new Event("resize"));  // redraw charts in the new colours
        // the server stores the choice and answers with a redirect we do not need to follow
        fetch(a.href, { credentials: "same-origin", redirect: "manual" }).catch(function () { location.href = a.href; });
      });
    });
  }

  // ---- Kontomenü in der Kopfzeile (Desktop) ------------------------------------------
  function startAccountMenu() {
    var btn = document.getElementById("account-toggle");
    if (!btn) return;
    var box = btn.parentNode;
    function set(open) {
      box.classList.toggle("open", open);
      btn.setAttribute("aria-expanded", String(open));
    }
    btn.addEventListener("click", function () { set(!box.classList.contains("open")); });
    document.addEventListener("keydown", function (ev) { if (ev.key === "Escape") set(false); });
    document.addEventListener("click", function (ev) { if (!box.contains(ev.target)) set(false); });
  }

  // ---- Ansicht: Kacheln / Liste (pro Browser gemerkt) ---------------------------
  function startViewToggle() {
    var grid = document.getElementById("server-grid");
    var buttons = document.querySelectorAll("[data-view]");
    if (!grid || !buttons.length) return;
    function apply(view) {
      grid.classList.toggle("list-view", view === "list");
      buttons.forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.view === view)); });
    }
    var saved = "list";
    try { saved = localStorage.getItem("hatchtower.view") || "list"; } catch (e) { /* ohne Speicher: Liste */ }
    apply(saved);
    buttons.forEach(function (b) {
      b.addEventListener("click", function () {
        apply(b.dataset.view);
        try { localStorage.setItem("hatchtower.view", b.dataset.view); } catch (e) { /* Speicher nicht verfügbar (z. B. privater Modus) */ }
      });
    });
  }

  // ---- Ankündigungen ausblenden (pro Browser gemerkt) ------------------------------
  function startAnnouncements() {
    document.querySelectorAll("[data-ann]").forEach(function (box) {
      var key = "hatchtower.ann." + box.dataset.ann;
      try { if (localStorage.getItem(key)) { box.remove(); return; } } catch (e) { /* ohne Speicher: zeigen */ }
      var btn = box.querySelector("[data-ann-close]");
      if (btn) btn.addEventListener("click", function () {
        try { localStorage.setItem(key, "1"); } catch (e) { /* Speicher nicht verfügbar (z. B. privater Modus) */ }
        box.remove();
      });
    });
  }

  // ---- Höhe der Kopfzeile für mitlaufende Leisten (bricht je nach Breite um) ------------------
  function startTopbarHeight() {
    var bar = document.querySelector(".sidebar-top");
    if (!bar) return;
    // only the phone layout has a bar at the top; on wider screens the navigation is a sidebar
    var phone = window.matchMedia("(max-width: 900px)");
    function apply() { document.documentElement.style.setProperty("--topbar-h", (phone.matches ? bar.offsetHeight : 0) + "px"); }
    if (phone.addEventListener) phone.addEventListener("change", apply);
    if (window.ResizeObserver) new ResizeObserver(apply).observe(bar);
    apply();
  }

  // ---- Felder zum Kopieren (z. B. Einladungslink) ----------------------------------------
  function startCopyFields() {
    document.querySelectorAll("[data-select-on-focus]").forEach(function (f) {
      f.addEventListener("focus", function () { f.select(); });
    });
  }

  // Installable app on Android: Chrome wants a service worker (only over HTTPS or on localhost)
  function startServiceWorker() {
    if (!("serviceWorker" in navigator) || !window.isSecureContext) return;
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(function () {});
  }

  // Home-screen app on iPad/iPhone (also when added from Chrome, which uses WebKit there): focusing the password
  // field brings up the AutoFill bar and WebKit scrolls the page, leaving it shifted although the short sign-in
  // pages fit on screen. Put it back, but not while the on-screen keyboard is up (then the pan reveals the field).
  function startStandaloneLoginFix() {
    if (!document.body.classList.contains("login-page")) return;
    var standalone = navigator.standalone || (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches);
    if (!standalone) return;
    var vv = window.visualViewport;
    function settle() {
      // clientHeight, not innerHeight: WebKit shrinks innerHeight along with its imagined keyboard
      var root = document.scrollingElement || document.documentElement;
      var height = document.documentElement.clientHeight;
      if (root.scrollHeight > height + 1) return;
      // A real on-screen keyboard shrinks the visible area; with a hardware keyboard WebKit (iPadOS) reports a
      // height of zero or less for the password field and scrolls into nothing
      if (vv && vv.height > 0 && vv.height < height - 150) return;
      if (window.scrollY || (vv && vv.offsetTop)) window.scrollTo(0, 0);
    }
    window.addEventListener("scroll", settle, { passive: true });
    if (vv) { vv.addEventListener("resize", settle); vv.addEventListener("scroll", settle); }
    // Typing fast, WebKit scrolls again between events, so check every frame while a field has the focus
    var watching = false;
    function watch() {
      settle();
      if (document.activeElement && document.activeElement.matches("input")) requestAnimationFrame(watch);
      else watching = false;
    }
    document.addEventListener("focusin", function () {
      if (!watching) { watching = true; requestAnimationFrame(watch); }
    });
    document.addEventListener("focusout", function () { setTimeout(settle, 100); });
  }


  H.startBrowserTimezone = startBrowserTimezone; H.startFormMemory = startFormMemory; H.startGlossary = startGlossary; H.checkDesktopMode = checkDesktopMode; H.startMenu = startMenu; H.startServerTabs = startServerTabs; H.startFolds = startFolds; H.startSubnav = startSubnav; H.startPresenceTab = startPresenceTab; H.startThemeSwitch = startThemeSwitch; H.startAccountMenu = startAccountMenu; H.startViewToggle = startViewToggle; H.startAnnouncements = startAnnouncements; H.startTopbarHeight = startTopbarHeight; H.startCopyFields = startCopyFields; H.startServiceWorker = startServiceWorker; H.startStandaloneLoginFix = startStandaloneLoginFix;
})(window.Hatchtower);
