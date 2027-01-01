(function () {
    "use strict";

    function addRow(button) {
        var target = document.querySelector(button.dataset.target || "");
        var template = document.querySelector(button.dataset.template || "");
        if (!target || !template) return;
        var fragment = template.content.cloneNode(true);
        target.appendChild(fragment);
    }

    function removeRow(button) {
        var row = button.closest(".additional-team-row, .additional-referee-row");
        if (row && row.parentElement) {
            row.parentElement.removeChild(row);
        }
    }

    function updateAssociationFields() {
        var teamSelect = document.getElementById("id_team");
        var derived = document.getElementById("team-association-derived");
        var derivedLabel = document.getElementById("team-association-derived-label");
        var selectWrapper = document.getElementById("team-association-select");
        if (!teamSelect || !derived || !selectWrapper) return;
        var dataNode = document.getElementById("flagfun-team-association-data");
        var data = {};
        if (dataNode) {
            try {
                data = JSON.parse(dataNode.textContent || "{}");
            } catch (error) {
                data = {};
            }
        }
        var info = data[teamSelect.value] || null;
        var hasAssociation = Boolean(info && info.association_id);
        derived.classList.toggle("d-none", !hasAssociation);
        selectWrapper.classList.toggle("d-none", hasAssociation);
        if (derivedLabel && hasAssociation) {
            derivedLabel.textContent = info.label || "";
        }
    }

    function setupAutocomplete(form) {
        var url = form.dataset.teamAutocompleteUrl;
        var datalist = document.getElementById("flagfun-team-options");
        if (!url || !datalist) return;
        var timer = null;
        var sequence = 0;
        function fetchOptions(input) {
            var query = (input.value || "").trim();
            var current = ++sequence;
            if (!query) {
                datalist.innerHTML = "";
                return;
            }
            var requestUrl = url + "?q=" + encodeURIComponent(query);
            fetch(requestUrl, {
                credentials: "same-origin",
                headers: { Accept: "application/json" },
            })
                .then(function (response) {
                    if (!response.ok) throw new Error("autocomplete failed");
                    return response.json();
                })
                .then(function (payload) {
                    if (current !== sequence) return;
                    var results = (payload && payload.results) || [];
                    datalist.innerHTML = "";
                    results.forEach(function (item) {
                        var value = item.value || item.label || item.description || item.name;
                        if (!value) return;
                        var option = document.createElement("option");
                        option.value = value;
                        datalist.appendChild(option);
                    });
                })
                .catch(function () {
                    if (current === sequence) datalist.innerHTML = "";
                });
        }
        form.addEventListener("input", function (event) {
            var input = event.target;
            if (!input || !input.matches || !input.matches("[data-team-autocomplete]")) return;
            window.clearTimeout(timer);
            timer = window.setTimeout(function () {
                fetchOptions(input);
            }, 200);
        });
    }

    document.addEventListener("DOMContentLoaded", function () {
        var form = document.getElementById("flagfun-form");
        if (!form) return;
        form.addEventListener("click", function (event) {
            var addButton = event.target.closest ? event.target.closest("[data-add-row]") : null;
            if (addButton) {
                addRow(addButton);
                return;
            }
            var removeButton = event.target.closest ? event.target.closest("[data-remove-row]") : null;
            if (removeButton) removeRow(removeButton);
        });
        var teamSelect = document.getElementById("id_team");
        if (teamSelect) {
            teamSelect.addEventListener("change", updateAssociationFields);
            updateAssociationFields();
        }
        setupAutocomplete(form);
    });
})();
