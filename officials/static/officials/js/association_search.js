// Filters the association's officials table by team, name or licence number.
// The numbers above the table stay totals of the whole association.
document.addEventListener("DOMContentLoaded", function () {
    const searchInput = document.getElementById("official-search");
    if (!searchInput) {
        return;
    }

    const shown = document.getElementById("official-search-shown");
    const rows = document.querySelectorAll("tr[data-search]");

    function filterRows() {
        const query = searchInput.value.trim().toLowerCase();
        let visibleCount = 0;

        rows.forEach(function (row) {
            const isMatch = row.getAttribute("data-search").toLowerCase().indexOf(query) !== -1;
            row.style.display = isMatch ? "" : "none";
            if (isMatch) {
                visibleCount += 1;
            }
        });

        shown.textContent = visibleCount;
    }

    searchInput.addEventListener("input", filterRows);
    // a browser restoring the page on "back" keeps the typed text
    window.addEventListener("pageshow", filterRows);
});
