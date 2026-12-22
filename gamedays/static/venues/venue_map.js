(function () {
  "use strict";

  function readJson(id) {
    var node = document.getElementById(id);
    return node ? JSON.parse(node.textContent) : null;
  }

  function element(tag, text, className) {
    var node = document.createElement(tag);
    if (text !== undefined && text !== null) {
      node.textContent = text;
    }
    if (className) {
      node.className = className;
    }
    return node;
  }

  function safeUrl(value) {
    if (!value) return null;
    var url;
    try {
      url = new URL(value, window.location.origin);
    } catch (error) {
      return null;
    }
    if (url.origin !== window.location.origin) return null;
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    return url.pathname + url.search + url.hash;
  }

  function venueLines(venue) {
    var lines = [];
    if (venue.name) lines.push(venue.name);
    if (venue.street) lines.push(venue.street);
    var cityLine = [venue.postal_code, venue.city].filter(Boolean).join(" ");
    if (cityLine) lines.push(cityLine);
    if (venue.country) lines.push(venue.country);
    return lines;
  }

  function popupContent(marker, labels) {
    var container = element("div", null, "venue-popup");
    var heading = element("h3", null, "h6 mb-1");
    var link = element(
      "a",
      marker.club.display_name || marker.club.name
    );
    var clubUrl = safeUrl(marker.club.url);
    if (clubUrl) {
      link.href = clubUrl;
    }
    heading.appendChild(link);
    container.appendChild(heading);
    if (marker.association) {
      container.appendChild(
        element(
          "div",
          marker.association.abbr + " – " + marker.association.name,
          "small text-muted mb-1"
        )
      );
    }
    venueLines(marker.venue).forEach(function (line) {
      container.appendChild(element("div", line));
    });
    if (marker.teams && marker.teams.length) {
      container.appendChild(
        element("div", labels.teams_heading, "small fw-bold mt-2")
      );
      var list = element("ul", null, "mb-0 small");
      marker.teams.forEach(function (team) {
        list.appendChild(element("li", team.display_name));
      });
      container.appendChild(list);
    } else {
      container.appendChild(element("div", labels.no_teams, "small text-muted mt-2"));
    }
    if (marker.next_gameday) {
      var next = marker.next_gameday;
      var nextLine = element("div", null, "small mt-2");
      nextLine.appendChild(element("strong", labels.next_gameday + ": "));
      var nextLink = element("a", next.name);
      var nextUrl = safeUrl(next.url);
      if (nextUrl) {
        nextLink.href = nextUrl;
      }
      nextLine.appendChild(nextLink);
      nextLine.appendChild(
        document.createTextNode(
          " (" + next.date + " " + next.start.slice(0, 5) + ", " + next.league_display + ")"
        )
      );
      container.appendChild(nextLine);
    }
    return container;
  }

  function renderCoverage(listNode, emptyNode, coverage, labels) {
    if (!listNode) return;
    listNode.textContent = "";
    coverage.forEach(function (item) {
      var row = element("li", null, "list-group-item");
      var link = element("a", item.club.display_name || item.club.name);
      var clubUrl = safeUrl(item.club.url);
      if (clubUrl) {
        link.href = clubUrl;
      }
      row.appendChild(link);
      if (item.association) {
        row.appendChild(
          element(
            "span",
            item.association.abbr,
            "badge bg-secondary ms-1"
          )
        );
      }
      if (item.venue_address) {
        row.appendChild(
          element("div", item.venue_address, "small text-muted")
        );
      }
      var reason =
        item.reason === "missing_venue"
          ? labels.missing_venue
          : labels.missing_coordinates;
      row.appendChild(
        element("span", reason, "badge bg-warning text-dark")
      );
      listNode.appendChild(row);
    });
    if (emptyNode) {
      emptyNode.hidden = coverage.length > 0;
    }
  }

  function init() {
    var mapElement = document.getElementById("venue-map");
    if (!mapElement || typeof L === "undefined") {
      return;
    }
    var initial = readJson("venue-map-initial");
    var labels = readJson("venue-map-labels") || {};
    if (!initial) {
      return;
    }

    var map = L.map(mapElement).setView([51.1657, 10.4515], 6);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
    }).addTo(map);
    var cluster =
      typeof L.markerClusterGroup === "function"
        ? L.markerClusterGroup()
        : L.layerGroup();
    map.addLayer(cluster);
    var coverageList = document.getElementById("venue-coverage-list");
    var coverageEmpty = document.getElementById("venue-coverage-empty");

    function render(payload) {
      cluster.clearLayers();
      var bounds = [];
      (payload.markers || []).forEach(function (marker) {
        var latlng = [marker.venue.latitude, marker.venue.longitude];
        bounds.push(latlng);
        var pin = L.marker(latlng);
        pin.bindPopup(popupContent(marker, labels));
        cluster.addLayer(pin);
      });
      if (bounds.length) {
        map.fitBounds(bounds, { padding: [20, 20], maxZoom: 13 });
      }
      renderCoverage(
        coverageList,
        coverageEmpty,
        payload.coverage || [],
        labels
      );
    }

    var filterIds = [
      "venue-filter-league",
      "venue-filter-season",
      "venue-filter-association",
      "venue-filter-category"
    ];
    function currentQuery() {
      var params = new URLSearchParams();
      filterIds.forEach(function (id) {
        var field = document.getElementById(id);
        if (field && field.value) {
          params.set(field.name, field.value);
        }
      });
      return params.toString();
    }

    var controller = null;
    function load() {
      if (controller) {
        controller.abort();
      }
      controller =
        typeof AbortController !== "undefined" ? new AbortController() : null;
      var query = currentQuery();
      var url =
        mapElement.dataset.endpoint + (query ? "?" + query : "");
      var options = { headers: { Accept: "application/json" } };
      if (controller) {
        options.signal = controller.signal;
      }
      fetch(url, options)
        .then(function (response) {
          if (!response.ok) {
            throw new Error("venue map request failed");
          }
          return response.json();
        })
        .then(render)
        .catch(function (error) {
          if (error && error.name === "AbortError") {
            return;
          }
        });
    }

    filterIds.forEach(function (id) {
      var field = document.getElementById(id);
      if (field) {
        field.addEventListener("change", load);
      }
    });
    var form = document.getElementById("venue-map-filters");
    if (form) {
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        load();
      });
    }
    render(initial);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
