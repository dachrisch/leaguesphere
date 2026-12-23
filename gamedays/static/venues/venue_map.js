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

  function venueCard(marker, labels) {
    var venue = marker.venue;
    if (!venue || !venue.address) return null;
    var card = element(
      "div",
      null,
      "card border-0 bg-light mt-2 venue-osm-card"
    );
    var body = element("div", null, "card-body p-2");
    body.appendChild(
      element(
        "div",
        (labels.venue_heading || "Spielort") + " · OpenStreetMap",
        "small fw-bold"
      )
    );
    venueLines(venue).forEach(function (line) {
      body.appendChild(element("div", line, "small"));
    });
    var latitude = encodeURIComponent(venue.latitude);
    var longitude = encodeURIComponent(venue.longitude);
    var mapLink = element(
      "a",
      labels.open_in_osm || "OpenStreetMap öffnen",
      "small d-inline-block mt-1"
    );
    mapLink.href =
      "https://www.openstreetmap.org/?mlat=" +
      latitude +
      "&mlon=" +
      longitude +
      "#map=17/" +
      latitude +
      "/" +
      longitude;
    mapLink.target = "_blank";
    mapLink.rel = "noopener";
    body.appendChild(mapLink);
    card.appendChild(body);
    return card;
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
    var osmCard = venueCard(marker, labels);
    if (osmCard) {
      container.appendChild(osmCard);
    }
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

  function clubEditUrl(labels, club) {
    if (!labels.club_edit_url_template || !club.slug) return null;
    return labels.club_edit_url_template.replace(
      "__club_slug__",
      encodeURIComponent(club.slug)
    );
  }

  var DEFAULT_MARKER_COLOR = "#3388ff";

  function entityColor(kind, entity) {
    if (!entity || entity.id === undefined || entity.id === null) {
      return "#777777";
    }
    var id = Number(entity.id);
    if (!Number.isFinite(id)) return "#777777";
    var offset = kind === "league" ? 40 : 0;
    var hue = (id * 137.508 + offset) % 360;
    return "hsl(" + hue.toFixed(1) + ", 65%, 45%)";
  }

  function markerLeague(marker) {
    if (!marker.leagues || !marker.leagues.length) return null;
    return marker.leagues[0];
  }

  function markerColor(marker, colorMode) {
    if (colorMode === "league") {
      return entityColor("league", markerLeague(marker));
    }
    if (colorMode === "association") {
      return entityColor("association", marker.association);
    }
    return DEFAULT_MARKER_COLOR;
  }

  function markerIcon(color) {
    return L.divIcon({
      className: "venue-map-marker",
      html:
        '<span class="venue-map-marker__dot" style="background-color:' +
        color +
        '"></span>',
      iconSize: [18, 18],
      iconAnchor: [9, 9],
      popupAnchor: [0, -10]
    });
  }

  function renderCoverage(listNode, emptyNode, coverage, labels) {
    if (!listNode) return;
    listNode.textContent = "";
    coverage.forEach(function (item) {
      var row = element("li", null, "list-group-item");
      var link = element("a", item.club.display_name || item.club.name);
      var clubUrl = safeUrl(clubEditUrl(labels, item.club) || item.club.url);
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
    var labels = readJson("venue-map-labels") || {};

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
    var legendNode = document.getElementById("venue-map-legend");
    var colorButtons = Array.prototype.slice.call(
      document.querySelectorAll("[data-color-mode]")
    );
    var colorMode = "association";
    var renderedMarkers = [];

    function updateMarkerColors() {
      renderedMarkers.forEach(function (entry) {
        entry.layer.setIcon(markerIcon(markerColor(entry.data, colorMode)));
      });
    }

    function renderLegend() {
      if (!legendNode) return;
      legendNode.textContent = "";
      if (!colorMode) return;
      var entries = {};
      var order = [];
      renderedMarkers.forEach(function (entry) {
        var entity =
          colorMode === "league"
            ? markerLeague(entry.data)
            : entry.data.association;
        if (!entity || entity.id === undefined || entity.id === null) return;
        var key = String(entity.id);
        if (!(key in entries)) {
          entries[key] = {
            name: entity.name,
            color: entityColor(colorMode, entity)
          };
          order.push(key);
        }
      });
      order.sort(function (a, b) {
        return entries[a].name.localeCompare(entries[b].name);
      });
      order.forEach(function (key) {
        var item = element("span", null, "venue-map-legend__item");
        var swatch = element("span", null, "venue-map-legend__swatch");
        swatch.style.backgroundColor = entries[key].color;
        item.appendChild(swatch);
        item.appendChild(document.createTextNode(entries[key].name));
        legendNode.appendChild(item);
      });
    }

    function setColorMode(mode) {
      colorMode =
        mode === "league" || mode === "association" ? mode : null;
      colorButtons.forEach(function (button) {
        var active = button.dataset.colorMode === colorMode;
        button.classList.toggle("btn-primary", active);
        button.classList.toggle("btn-outline-primary", !active);
        button.setAttribute("aria-pressed", active ? "true" : "false");
      });
      updateMarkerColors();
      renderLegend();
    }

    function render(payload) {
      cluster.clearLayers();
      renderedMarkers = [];
      var bounds = [];
      (payload.markers || []).forEach(function (marker) {
        var latlng = [marker.venue.latitude, marker.venue.longitude];
        bounds.push(latlng);
        var pin = L.marker(latlng, {
          icon: markerIcon(markerColor(marker, colorMode))
        });
        pin.bindPopup(popupContent(marker, labels));
        cluster.addLayer(pin);
        renderedMarkers.push({ layer: pin, data: marker });
      });
      if (bounds.length) {
        map.fitBounds(bounds, { padding: [20, 20], maxZoom: 13 });
      }
      renderLegend();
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

    function selectedValue(id) {
      var field = document.getElementById(id);
      return field ? field.value : "";
    }

    function syncColorModeFromSelects() {
      var league = selectedValue("venue-filter-league");
      var association = selectedValue("venue-filter-association");
      if (league && association) {
        setColorMode(null);
      } else if (league) {
        setColorMode("association");
      } else if (association) {
        setColorMode("league");
      } else {
        setColorMode("association");
      }
    }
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

    colorButtons.forEach(function (button) {
      button.addEventListener("click", function (event) {
        event.preventDefault();
        var mode = button.dataset.colorMode;
        setColorMode(colorMode === mode ? null : mode);
      });
    });

    filterIds.forEach(function (id) {
      var field = document.getElementById(id);
      if (field) {
        field.addEventListener("change", function () {
          if (
            id === "venue-filter-league" ||
            id === "venue-filter-association"
          ) {
            syncColorModeFromSelects();
          }
          load();
        });
      }
    });
    var form = document.getElementById("venue-map-filters");
    if (form) {
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        load();
      });
    }
    setColorMode("association");
    load();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
