/* The site header's ticker entry: LIVE / heute / Liveticker.
 *
 * The state changes slowly (a game starts, the last result lands), so one poll
 * per minute is enough, and only while the tab is visible. The server caches
 * the same answer for 30 s and the response is small. Every failure is
 * swallowed on purpose: the header keeps the server-rendered state and the
 * next tick retries.
 */
(function () {
  "use strict";

  var ENDPOINT = "/liveticker/status/";
  var REFRESH_MS = 60000;

  function paint(nav) {
    if (!nav || !nav.href) {
      return;
    }
    document.querySelectorAll("[data-live-nav]").forEach(function (link) {
      link.dataset.state = nav.state;
      if (nav.live_count !== undefined) {
        link.dataset.liveCount = nav.live_count;
      }
      link.href = nav.href;
      link.setAttribute("aria-label", nav.aria_label);
      var label = link.querySelector(".ls-ticker__label");
      if (!label) {
        return;
      }
      if (nav.state === "live") {
        // The live pill shows "Live · N" (desktop) or the dot plus N
        // (mobile, where CSS hides the word); keep the same span structure
        // as the server-rendered live branch.
        label.textContent = "";
        var word = document.createElement("span");
        word.className = "ls-ticker__word";
        word.textContent = link.dataset.livePrefix || "Live · ";
        label.appendChild(word);
        label.appendChild(
          document.createTextNode(String(nav.live_count || 0))
        );
      } else {
        label.textContent = nav.label;
      }
    });
  }

  function refresh() {
    if (document.visibilityState !== "visible") {
      return;
    }
    fetch(ENDPOINT, { cache: "no-store", headers: { Accept: "application/json" } })
      .then(function (response) {
        if (!response.ok) {
          throw new Error("liveticker status: " + response.status);
        }
        return response.json();
      })
      .then(paint)
      .catch(function () {
        /* keep the rendered state, retry on the next tick */
      });
  }

  window.setInterval(refresh, REFRESH_MS);

  // A tab that comes back after being hidden would otherwise wait up to a
  // minute for the next tick.
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible") {
      refresh();
    }
  });
})();
