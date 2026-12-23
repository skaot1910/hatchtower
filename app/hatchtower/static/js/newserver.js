"use strict";
// Hatchtower – guided "Create server": game search, the server name into the in-game name, random passwords,
// waiting for a new server. Console hints for well-known start problems (EULA, Java, port, RAM, disk, Steam).

(function (H) {
  var tr = H.tr;

  function startGameSearch() {
    var input = document.getElementById("game-search");
    var grid = document.getElementById("game-grid");
    if (!input || !grid) return;
    var none = document.getElementById("game-none");
    input.addEventListener("input", function () {
      var q = input.value.trim().toLowerCase();
      var shown = 0;
      grid.querySelectorAll("[data-game]").forEach(function (tile) {
        var hit = !q || tile.dataset.game.indexOf(q) !== -1;
        tile.hidden = !hit;
        if (hit) shown += 1;
      });
      if (none) none.hidden = shown > 0;
    });
  }

  // The server name goes into a name variable of the game as long as that one still has its default
  function startNameSync() {
    var source = document.querySelector("[data-name-source]");
    var target = document.querySelector("[data-name-target]");
    if (!source || !target) return;
    var touched = target.value !== "" && target.value !== target.dataset.default;
    target.addEventListener("input", function () { touched = true; });
    source.addEventListener("input", function () {
      if (touched) return;
      var max = parseInt(target.getAttribute("maxlength") || "0", 10);
      target.value = max ? source.value.slice(0, max) : source.value;
    });
  }

  function startPasswordButtons() {
    document.querySelectorAll("[data-generate-password]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var input = btn.parentNode.querySelector("input");
        var chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789";
        var max = parseInt(input.getAttribute("maxlength") || "16", 10);
        var bytes = new Uint8Array(Math.min(16, max));
        crypto.getRandomValues(bytes);
        input.value = Array.prototype.map.call(bytes, function (b) { return chars[b % chars.length]; }).join("");
        input.dispatchEvent(new Event("input"));
      });
    });
  }

  // Typing into "Eigene Größe" selects that card
  function startCustomSize() {
    document.querySelectorAll("[data-custom-size]").forEach(function (input) {
      input.addEventListener("focus", function () {
        var radio = input.closest(".size-card").querySelector('input[type="radio"]');
        if (radio) radio.checked = true;
      });
    });
  }

  function startServerWaiting() {
    var box = document.getElementById("server-waiting");
    if (!box) return;
    setTimeout(function () { location.reload(); }, parseInt(box.dataset.reload || "3000", 10));
  }

  // Console lines that point to a known problem; the first group of "java" is the Java version needed
  var CONSOLE_HINTS = [
    ["eula", /agree to the EULA|eula\.txt for more info/i],
    ["java", /requires running the server with Java (\d+)|class file version (\d+)\.\d+|UnsupportedClassVersionError|requires Java (\d+)/i],
    ["port", /Address already in use|FAILED TO BIND TO PORT|BindException|port is already in use/i],
    ["memory", /OutOfMemoryError|Cannot allocate memory|out of memory/i],
    ["disk", /No space left on device|Disk quota exceeded/i],
    ["steam", /Error! App '\d+' state is 0x[0-9a-f]+ after update job|Failed to install app '\d+'/i]
  ];

  // A server that got up (or a new start) makes old hints obsolete
  var STARTED = /Done \(\d|\bServer started\b|startup complete|^\[Hatchtower\].*:\s*(running|starting)\s*$/i;

  function consoleHint(text) {
    var box = document.getElementById("console-hints");
    if (!box) return;
    if (STARTED.test(text)) {
      box.querySelectorAll("[data-console-hint]").forEach(function (el) { el.hidden = true; });
      return;
    }
    CONSOLE_HINTS.forEach(function (h) {
      var m = text.match(h[1]);
      if (!m) return;
      var el = box.querySelector('[data-console-hint="' + h[0] + '"]');
      if (!el) return;
      el.hidden = false;
      if (h[0] === "java") {
        var n = m[1] || m[3] || (m[2] ? String(parseInt(m[2], 10) - 44) : "");
        var slot = el.querySelector("[data-hint-n]");
        if (slot && n) slot.textContent = tr("(Java {n})", { n: n });
      }
    });
  }

  H.consoleHint = consoleHint;
  H.startNewServer = function () {
    startGameSearch();
    startNameSync();
    startPasswordButtons();
    startCustomSize();
    startServerWaiting();
  };
})(window.Hatchtower);
