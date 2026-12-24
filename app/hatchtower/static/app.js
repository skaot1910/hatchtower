"use strict";
// Hatchtower – starts the parts of the page once it is loaded. The parts live in static/js/ (core.js first),
// loaded by base.html before this file.

(function (H) {
  document.addEventListener("DOMContentLoaded", function () {
    H.startBrowserTimezone();
    H.startFormMemory();
    H.startGlossary();
    H.startServiceWorker();
    H.startStandaloneLoginFix();
    H.startAnnouncements();
    H.startFavorites();
    H.startBulk();
    H.startLogArchive();
    H.startStatusPage();
    H.startCopyFields();
    H.startPasswordOptIn();
    H.startUpdateProgress();
    H.startBackups();
    H.paintBars(document);
    document.querySelectorAll("[data-c]").forEach(function (el) { el.style.background = el.dataset.c; });
    H.startMenu();
    H.startAccountMenu();
    H.startThemeSwitch();
    H.startServerTabs();
    H.startFolds();
    H.startSubnav();
    H.startPresenceTab();
    H.checkDesktopMode();
    H.startViewToggle();
    H.startStatusFilter();
    H.startUserFilter();
    H.startTopbarHeight();
    H.startSort();
    H.startFileSelection();
    H.startFileSearch();
    H.startCharts();
    H.startControls();
    H.startLive();
    H.startConsole();
    H.startPermissions();
    H.startSizeHints();
    H.startGroupEditor();
    H.startPanelChoice();
    H.startBackupJobNew();
    H.startNewServer();
  });
})(window.Hatchtower);
