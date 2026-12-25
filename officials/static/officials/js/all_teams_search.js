// Filters the club/team cards on the "all teams" list by club or team name.
// Whitespace-separated search terms are case-insensitive regex fragments
// matched in order, so "a lions" matches "Augsburg Lions", "Alzey Lions" and
// "Aschaffenburg Stallions U16"; invalid regex falls back to literal terms.
document.addEventListener("DOMContentLoaded", function () {
    const searchInput = document.getElementById("team-search");
    if (!searchInput) {
        return;
    }

    function escapeRegex(value) {
        return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    }

    function searchPattern(rawQuery) {
        const query = String(rawQuery || "").trim();
        if (!query) {
            return null;
        }
        const terms = query.split(/\s+/);
        try {
            return new RegExp(terms.join(".*"), "i");
        } catch (error) {
            return new RegExp(
                terms.map(escapeRegex).join(".*"),
                "i"
            );
        }
    }

    function matches(pattern, value) {
        return pattern === null || pattern.test(value || "");
    }

    const clubCards = document.querySelectorAll(".club-card");

    searchInput.addEventListener("input", function () {
        const pattern = searchPattern(searchInput.value);

        clubCards.forEach(function (card) {
            const clubName = card.getAttribute("data-club-name") || "";
            const clubMatches = matches(pattern, clubName);
            const teamRows = card.querySelectorAll(".team-card");
            let visibleCount = 0;

            teamRows.forEach(function (row) {
                const teamName = row.getAttribute("data-team-name") || "";
                const isMatch =
                    matches(pattern, teamName) ||
                    matches(pattern, `${clubName} ${teamName}`) ||
                    clubMatches;
                row.style.display = isMatch ? "" : "none";
                if (isMatch) {
                    visibleCount += 1;
                }
            });

            if (!teamRows.length) {
                card.style.display = pattern === null || clubMatches ? "" : "none";
                return;
            }
            card.style.display = visibleCount > 0 ? "" : "none";
        });
    });
});
