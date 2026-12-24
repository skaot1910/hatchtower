"use strict";
// Hatchtower – Shared helpers: translations, bars, CSRF, toasts, JSON requests, number and time formats.
// Loaded first; the other files in static/js/ take what they need from window.Hatchtower.

(function () {
  // ---- Sprache --------------------------------------------------------------
  // Übersetzungen liefert der Server im <script id="i18n">; deutsche Texte sind der Schlüssel.
  var I18N = (function () {
    try { return JSON.parse(document.getElementById("i18n").textContent); } catch (e) { return {}; }
  })();
  var LOCALE = I18N.locale || "de-DE";
  var TEXTS = I18N.texts || {};
  var PANEL = I18N.panel || "Pterodactyl";
  function tr(text, values) {
    var out = (TEXTS[text] || text).split("{panel}").join(PANEL);
    if (values) Object.keys(values).forEach(function (k) { out = out.split("{" + k + "}").join(values[k]); });
    return out;
  }
  function dec(value) { return LOCALE.indexOf("de") === 0 ? String(value).replace(".", ",") : String(value); }

  // ---- Balken ---------------------------------------------------------------
  function paintBar(el, pct) {
    pct = Math.max(0, Math.min(100, Number(pct) || 0));
    el.style.width = pct + "%";
    el.classList.toggle("warn", pct >= 75 && pct < 90);
    el.classList.toggle("crit", pct >= 90);
  }
  function paintBars(root) {
    root.querySelectorAll("[data-pct]").forEach(function (el) { paintBar(el, el.dataset.pct); });
  }

  function csrfToken() {
    var m = document.querySelector('meta[name="csrf-token"]');
    return m ? m.content : "";
  }

  function toast(text, ok) {
    var box = document.getElementById("toasts");
    if (!box) return;
    var el = document.createElement("div");
    el.className = "toast " + (ok ? "ok" : "err");
    el.textContent = text;
    box.appendChild(el);
    setTimeout(function () { el.remove(); }, ok ? 4000 : 7000);
  }

  // Session over: sign in and come back to this page
  function toLogin() {
    var here = location.pathname + location.search;
    location.href = "/login" + (here === "/" ? "" : "?next=" + encodeURIComponent(here));
  }

  function postJson(url, body) {
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken(), Accept: "application/json" },
      body: JSON.stringify(body),
    }).then(function (r) {
      if (r.status === 401) { toLogin(); throw new Error("login"); }
      return r.json().catch(function () { return {}; }).then(function (data) {
        if (!r.ok) throw new Error(data.error || tr("Fehler {code}", { code: r.status }));
        return data;
      });
    });
  }

  function fmtBytes(v, perSecond) {
    var units = perSecond ? ["B/s", "KB/s", "MB/s", "GB/s"] : ["B", "KB", "MB", "GB", "TB"];
    var i = 0;
    while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
    return dec(v >= 100 || i === 0 ? Math.round(v) : v.toFixed(1)) + " " + units[i];
  }
  // Uhrzeiten in der Zeitzone, die in Hatchtower eingestellt ist (nicht die des Browsers)
  var TZ = (document.querySelector('meta[name="timezone"]') || {}).content || undefined;
  function fmtClock(ts, withSeconds) {
    var opts = { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: TZ };
    if (withSeconds) opts.second = "2-digit";
    try { return new Intl.DateTimeFormat(LOCALE, opts).format(new Date(ts * 1000)); }
    catch (e) { delete opts.timeZone; return new Intl.DateTimeFormat(LOCALE, opts).format(new Date(ts * 1000)); }
  }
  function fmtDay(ts) {
    try { return new Intl.DateTimeFormat(LOCALE, { day: "2-digit", month: "2-digit", timeZone: TZ }).format(new Date(ts * 1000)); }
    catch (e) { return new Date(ts * 1000).toLocaleDateString(LOCALE, { day: "2-digit", month: "2-digit" }); }
  }
  function cssVar(name, fallback) {
    var v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return v || fallback;
  }


  window.Hatchtower = {
    LOCALE: LOCALE,
    tr: tr,
    dec: dec,
    paintBar: paintBar,
    paintBars: paintBars,
    toast: toast,
    postJson: postJson,
    toLogin: toLogin,
    fmtBytes: fmtBytes,
    fmtClock: fmtClock,
    fmtDay: fmtDay,
    cssVar: cssVar
  };
})();
