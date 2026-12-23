(function () {
  "use strict";

  var ADDRESS_FIELDS = [
    "venue_name",
    "venue_street",
    "venue_postal_code",
    "venue_city",
    "venue_country"
  ];

  function readJson(id) {
    var node = document.getElementById(id);
    return node ? JSON.parse(node.textContent) : null;
  }

  function coordinate(input) {
    if (!input || input.value.trim() === "") return null;
    var value = Number(input.value);
    return Number.isFinite(value) ? value : null;
  }

  function init() {
    var mapElement = document.getElementById("club-venue-map");
    if (!mapElement || typeof L === "undefined") {
      return;
    }
    var labels = readJson("club-venue-map-labels") || {};
    var latitudeInput = document.getElementById("id_venue_latitude");
    var longitudeInput = document.getElementById("id_venue_longitude");
    var overrideInput = document.getElementById("id_venue_coordinate_override");
    var searchButton = document.getElementById("club-venue-map-update");
    var statusNode = document.getElementById("club-venue-map-status");
    var addressInputs = ADDRESS_FIELDS.map(function (name) {
      return document.getElementById("id_" + name);
    }).filter(Boolean);

    var map = L.map(mapElement).setView([51.1657, 10.4515], 6);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
    }).addTo(map);

    var marker = null;
    var lastQuery = null;
    var pendingGeocode = null;

    function setStatus(text) {
      if (statusNode) {
        statusNode.textContent = text || "";
      }
    }

    function setInputs(latitude, longitude) {
      if (latitudeInput) latitudeInput.value = latitude.toFixed(6);
      if (longitudeInput) longitudeInput.value = longitude.toFixed(6);
    }

    function onMarkerMoved() {
      if (!marker) return;
      var position = marker.getLatLng();
      setInputs(position.lat, position.lng);
      if (overrideInput) overrideInput.checked = true;
    }

    function placeMarker(latitude, longitude, options) {
      if (!marker) {
        marker = L.marker([latitude, longitude], { draggable: true }).addTo(map);
        marker.on("dragend", onMarkerMoved);
      } else {
        marker.setLatLng([latitude, longitude]);
      }
      if (options && options.center) {
        map.setView([latitude, longitude], 15);
      }
      if (options && options.store) {
        setInputs(latitude, longitude);
      }
    }

    map.on("click", function (event) {
      placeMarker(event.latlng.lat, event.latlng.lng, { store: true });
      if (overrideInput) overrideInput.checked = true;
    });

    function storedCoordinates() {
      var latitude = coordinate(latitudeInput);
      var longitude = coordinate(longitudeInput);
      if (latitude === null || longitude === null) return null;
      if (latitude < -90 || latitude > 90) return null;
      if (longitude < -180 || longitude > 180) return null;
      return [latitude, longitude];
    }

    function addressParams() {
      var params = new URLSearchParams();
      addressInputs.forEach(function (input) {
        var name = input.id.replace(/^id_/, "");
        var value = input.value.trim();
        if (value) params.set(name, value);
      });
      return params;
    }

    function geocode(store) {
      var params = addressParams();
      var query = params.toString();
      if (!query) {
        setStatus(labels.geocode_failed || "");
        return;
      }
      if (pendingGeocode && pendingGeocode.abort) {
        pendingGeocode.abort();
      }
      pendingGeocode =
        typeof AbortController !== "undefined" ? new AbortController() : null;
      var url =
        mapElement.dataset.geocodeEndpoint + "?" + query;
      setStatus(labels.searching || "");
      var options = { headers: { Accept: "application/json" } };
      if (pendingGeocode) options.signal = pendingGeocode.signal;
      fetch(url, options)
        .then(function (response) {
          if (!response.ok && response.status !== 400) {
            throw new Error("venue geocode request failed");
          }
          return response.json();
        })
        .then(function (payload) {
          lastQuery = query;
          if (payload && payload.found) {
            var latitude = Number(payload.latitude);
            var longitude = Number(payload.longitude);
            if (Number.isFinite(latitude) && Number.isFinite(longitude)) {
              placeMarker(latitude, longitude, { center: true, store: store });
              setStatus("");
              return;
            }
          }
          setStatus(labels.geocode_failed || "");
        })
        .catch(function (error) {
          if (error && error.name === "AbortError") return;
          setStatus(labels.geocode_failed || "");
        });
    }

    var stored = storedCoordinates();
    if (stored) {
      placeMarker(stored[0], stored[1], { center: true, store: false });
    } else if (addressParams().toString()) {
      geocode(true);
    }

    if (searchButton) {
      searchButton.addEventListener("click", function (event) {
        event.preventDefault();
        lastQuery = null;
        geocode(true);
      });
    }

    addressInputs.forEach(function (input) {
      input.addEventListener("change", function () {
        var query = addressParams().toString();
        if (query && query !== lastQuery) {
          geocode(true);
        }
      });
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
