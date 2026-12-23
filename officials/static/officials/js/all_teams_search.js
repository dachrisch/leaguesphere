// Filters the club/team cards on the "all teams" list by club or team name,
// hiding team rows that do not match and clubs with no visible team.
document.addEventListener("DOMContentLoaded", function () {
    const searchInput = document.getElementById("team-search");
    if (!searchInput) {
        return;
    }

    const clubCards = document.querySelectorAll(".club-card");

    searchInput.addEventListener("input", function () {
        const query = searchInput.value.trim().toLowerCase();

        clubCards.forEach(function (card) {
            const clubName = card.getAttribute("data-club-name") || "";
            const clubMatches = !query || clubName.indexOf(query) !== -1;
            const teamRows = card.querySelectorAll(".team-card");
            let visibleCount = 0;

            teamRows.forEach(function (row) {
                const teamName = row.getAttribute("data-team-name") || "";
                const isMatch = !query || clubMatches || teamName.indexOf(query) !== -1;
                row.style.display = isMatch ? "" : "none";
                if (isMatch) {
                    visibleCount += 1;
                }
            });

            if (!teamRows.length) {
                card.style.display = !query || clubMatches ? "" : "none";
                return;
            }
            card.style.display = visibleCount > 0 ? "" : "none";
        });
    });
});
