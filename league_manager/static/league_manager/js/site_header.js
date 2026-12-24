/* Site header interactions (option D): "Alle Bereiche" panel, mobile sheets,
 * account menu, focus trap/return and keyboard shortcuts. No framework.
 *
 * Everything is progressive: the markup already contains the panel, sheets
 * and links; this script only opens/closes them, moves the omnisearch mount
 * into the mobile search sheet while it is open, and keeps aria-expanded in
 * sync.
 */
(function () {
  "use strict";

  var header = document.querySelector("[data-site-header]");
  if (!header) {
    return;
  }

  var FOCUSABLE =
    'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"])';

  var panel = header.querySelector("[data-panel]");
  var panelTriggers = Array.prototype.slice.call(
    header.querySelectorAll("[data-panel-toggle]")
  );
  var panelClose = header.querySelector("[data-panel-close]");

  var sheet = header.querySelector("[data-mobile-sheet]");
  var sheetTriggers = Array.prototype.slice.call(
    header.querySelectorAll("[data-sheet-toggle]")
  );
  var sheetClose = header.querySelector("[data-sheet-close]");

  var searchSheet = header.querySelector("[data-mobile-search]");
  var searchTriggers = Array.prototype.slice.call(
    header.querySelectorAll("[data-search-trigger]")
  );
  var searchClose = header.querySelector("[data-search-close]");
  var desktopSearchSlot = header.querySelector("[data-search-desktop]");
  var searchSurface = header.querySelector("[data-search-surface]");
  var mobileSearchMount = header.querySelector("[data-mobile-search-mount]");

  var accountMenu = header.querySelector("[data-account-menu]");
  var accountTriggers = Array.prototype.slice.call(
    header.querySelectorAll("[data-account-toggle]")
  );

  var desktopBar = header.querySelector(".ls-bar--desktop");
  var lastPanelTrigger = null;
  var lastSheetTrigger = null;
  var lastSearchTrigger = null;
  var lastAccountTrigger = null;

  function isVisible(element) {
    return !!(
      element &&
      (element.offsetWidth || element.offsetHeight || element.getClientRects().length)
    );
  }

  function focusables(root) {
    return Array.prototype.filter.call(
      root.querySelectorAll(FOCUSABLE),
      isVisible
    );
  }

  function restoreFocus(element) {
    if (element && isVisible(element) && typeof element.focus === "function") {
      element.focus();
    }
  }

  function syncExpanded(triggers, expanded) {
    triggers.forEach(function (trigger) {
      trigger.setAttribute("aria-expanded", expanded ? "true" : "false");
    });
  }

  function updateScrollLock() {
    var locked =
      (sheet && !sheet.hidden) || (searchSheet && !searchSheet.hidden);
    document.documentElement.classList.toggle("ls-sheet-open", !!locked);
  }

  function trapFocus(event, container) {
    var items = focusables(container);
    if (!items.length) {
      event.preventDefault();
      return;
    }
    var first = items[0];
    var last = items[items.length - 1];
    var active = document.activeElement;
    if (!container.contains(active)) {
      event.preventDefault();
      first.focus();
      return;
    }
    if (event.shiftKey && active === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && active === last) {
      event.preventDefault();
      first.focus();
    }
  }

  /* "Alle Bereiche" panel (desktop) ------------------------------------ */
  function openPanel(trigger) {
    if (!panel) {
      return;
    }
    closeAccount(false);
    panel.hidden = false;
    lastPanelTrigger = trigger;
    syncExpanded(panelTriggers, true);
    if (panelClose) {
      panelClose.focus();
    } else {
      var items = focusables(panel);
      if (items.length) {
        items[0].focus();
      }
    }
  }

  function closePanel(returnFocus) {
    if (!panel || panel.hidden) {
      return;
    }
    panel.hidden = true;
    syncExpanded(panelTriggers, false);
    if (returnFocus) {
      restoreFocus(lastPanelTrigger);
    }
  }

  panelTriggers.forEach(function (trigger) {
    trigger.addEventListener("click", function () {
      if (panel && !panel.hidden) {
        closePanel(true);
      } else {
        openPanel(trigger);
      }
    });
  });
  if (panelClose) {
    panelClose.addEventListener("click", function () {
      closePanel(true);
    });
  }

  /* Mobile menu sheet -------------------------------------------------- */
  function openSheet(trigger) {
    if (!sheet) {
      return;
    }
    closeAccount(false);
    closePanel(false);
    sheet.hidden = false;
    lastSheetTrigger = trigger;
    syncExpanded(sheetTriggers, true);
    updateScrollLock();
    var items = focusables(sheet);
    if (items.length) {
      items[0].focus();
    } else if (sheetClose) {
      sheetClose.focus();
    }
  }

  function closeSheet(returnFocus) {
    if (!sheet || sheet.hidden) {
      return;
    }
    sheet.hidden = true;
    syncExpanded(sheetTriggers, false);
    updateScrollLock();
    if (returnFocus) {
      restoreFocus(lastSheetTrigger);
    }
  }

  sheetTriggers.forEach(function (trigger) {
    trigger.addEventListener("click", function () {
      if (sheet && !sheet.hidden) {
        closeSheet(true);
      } else {
        openSheet(trigger);
      }
    });
  });
  if (sheetClose) {
    sheetClose.addEventListener("click", function () {
      closeSheet(true);
    });
  }

  /* Mobile full-screen search ----------------------------------------- */
  function focusSearchInput() {
    if (!searchSurface) {
      if (searchClose) {
        searchClose.focus();
      }
      return;
    }
    var input = searchSurface.querySelector(
      "input, textarea, [contenteditable='true']"
    );
    if (input && isVisible(input)) {
      input.focus();
      if (typeof input.select === "function") {
        input.select();
      }
    } else if (searchClose) {
      searchClose.focus();
    }
  }

  function openSearch(trigger) {
    if (!searchSheet) {
      return;
    }
    closePanel(false);
    closeAccount(false);
    if (searchSurface && mobileSearchMount) {
      mobileSearchMount.appendChild(searchSurface);
    }
    searchSheet.hidden = false;
    lastSearchTrigger = trigger || null;
    syncExpanded(searchTriggers, true);
    updateScrollLock();
    focusSearchInput();
  }

  function closeSearch(returnFocus) {
    if (!searchSheet || searchSheet.hidden) {
      return;
    }
    searchSheet.hidden = true;
    syncExpanded(searchTriggers, false);
    if (searchSurface && desktopSearchSlot) {
      desktopSearchSlot.appendChild(searchSurface);
    }
    updateScrollLock();
    if (returnFocus) {
      restoreFocus(lastSearchTrigger);
    }
  }

  searchTriggers.forEach(function (trigger) {
    trigger.addEventListener("click", function () {
      openSearch(trigger);
    });
  });
  if (searchClose) {
    searchClose.addEventListener("click", function () {
      closeSearch(true);
    });
  }

  /* Account menu ------------------------------------------------------- */
  function openAccount(trigger) {
    if (!accountMenu) {
      return;
    }
    closePanel(false);
    accountMenu.hidden = false;
    lastAccountTrigger = trigger;
    syncExpanded(accountTriggers, true);
    var items = focusables(accountMenu);
    if (items.length) {
      items[0].focus();
    }
  }

  function closeAccount(returnFocus) {
    if (!accountMenu || accountMenu.hidden) {
      return;
    }
    accountMenu.hidden = true;
    syncExpanded(accountTriggers, false);
    if (returnFocus) {
      restoreFocus(lastAccountTrigger);
    }
  }

  accountTriggers.forEach(function (trigger) {
    trigger.addEventListener("click", function () {
      if (accountMenu && !accountMenu.hidden) {
        closeAccount(true);
      } else {
        openAccount(trigger);
      }
    });
  });

  /* Language switch: the server wrote `next` at page load, but an embedded
   * app may have navigated since. Return to the URL shown now. */
  header.addEventListener("click", function (event) {
    var target = event.target;
    var link =
      target instanceof Element &&
      target.closest("[data-language-switcher] a[hreflang]");
    if (link) {
      var url = new URL(link.href);
      url.searchParams.set(
        "next",
        window.location.pathname + window.location.search
      );
      link.href = url.toString();
    }
  });

  /* Outside click, Escape, focus trap and Ctrl/Cmd+K ------------------- */
  document.addEventListener("click", function (event) {
    var target = event.target;
    if (!(target instanceof Element)) {
      return;
    }
    if (
      panel &&
      !panel.hidden &&
      !panel.contains(target) &&
      !target.closest("[data-panel-toggle]")
    ) {
      closePanel(false);
    }
    if (
      accountMenu &&
      !accountMenu.hidden &&
      !accountMenu.contains(target) &&
      !target.closest("[data-account-toggle]")
    ) {
      closeAccount(false);
    }
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") {
      if (searchSheet && !searchSheet.hidden) {
        event.preventDefault();
        closeSearch(true);
        return;
      }
      if (sheet && !sheet.hidden) {
        event.preventDefault();
        closeSheet(true);
        return;
      }
      if (panel && !panel.hidden) {
        event.preventDefault();
        closePanel(true);
        return;
      }
      if (accountMenu && !accountMenu.hidden) {
        event.preventDefault();
        closeAccount(true);
        return;
      }
    }

    if (event.key === "Tab") {
      if (searchSheet && !searchSheet.hidden) {
        trapFocus(event, searchSheet);
      } else if (sheet && !sheet.hidden) {
        trapFocus(event, sheet);
      }
    }

    if (
      (event.ctrlKey || event.metaKey) &&
      !event.altKey &&
      (event.key === "k" || event.key === "K")
    ) {
      var desktop = isVisible(desktopBar);
      var input = searchSurface
        ? searchSurface.querySelector("input, textarea")
        : null;
      if (desktop && input && isVisible(input)) {
        event.preventDefault();
        input.focus();
        if (typeof input.select === "function") {
          input.select();
        }
      } else if (searchSheet) {
        event.preventDefault();
        var trigger =
          sheet && !sheet.hidden
            ? sheet.querySelector("[data-search-trigger]")
            : searchTriggers[0];
        openSearch(trigger);
      }
    }
  });

  /* Close overlays when crossing the 1200 px breakpoint --------------- */
  if (typeof window.matchMedia === "function") {
    var desktopQuery = window.matchMedia("(min-width: 1200px)");
    var onBreakpointChange = function (event) {
      if (event.matches) {
        closeSheet(false);
        closeSearch(false);
      } else {
        closePanel(false);
      }
      closeAccount(false);
    };
    if (typeof desktopQuery.addEventListener === "function") {
      desktopQuery.addEventListener("change", onBreakpointChange);
    } else if (typeof desktopQuery.addListener === "function") {
      desktopQuery.addListener(onBreakpointChange);
    }
  }
})();
