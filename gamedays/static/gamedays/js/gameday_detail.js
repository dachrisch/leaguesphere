/* The gameday page: team search, section tabs, focus in the admin panel.
   Without this script every section is visible and the tabs are jump links. */
(() => {
  const page = document.querySelector("[data-gameday-page]");

  const search = page.querySelector("[data-schedule-search]");
  if (search) {
    const input = search.querySelector("input");
    const status = search.querySelector("[data-schedule-empty]");
    const emptyText = search.querySelector("template").innerHTML;
    const rows = [...page.querySelectorAll("#schedule tbody tr")];
    const teams = (row) =>
      [...row.querySelectorAll(".schedule-home, .schedule-away")].map((cell) => cell.textContent.toLowerCase());
    const filter = () => {
      const term = input.value.trim().toLowerCase();
      rows.forEach((row) => {
        row.hidden = !teams(row).some((name) => name.includes(term));
      });
      status.innerHTML = rows.every((row) => row.hidden) ? emptyText : "";
    };
    input.addEventListener("input", filter);
    search.hidden = false;
    // the browser may have kept the text of an earlier visit
    filter();
  }

  // Embedded pages have no tabs and keep every section visible.
  const tabs = page.querySelector("[data-gameday-tabs]");
  if (tabs) {
    const links = [...tabs.querySelectorAll("a")];
    const sections = [...page.querySelectorAll(".gameday-section")];
    const show = () => {
      const target = document.getElementById(window.location.hash.slice(1));
      const active = target?.closest(".gameday-section") ?? sections[0];
      sections.forEach((section) => {
        section.classList.toggle("is-inactive", section !== active);
      });
      links.forEach((link) => {
        if (link.hash === `#${active.id}`) {
          link.setAttribute("aria-current", "true");
          // a narrow tab bar scrolls inside itself
          tabs.scrollLeft = link.offsetLeft - (tabs.clientWidth - link.offsetWidth) / 2;
        } else {
          link.removeAttribute("aria-current");
        }
      });
      // a link to something inside a section, e.g. #game-12
      if (target && target !== active && active.contains(target)) target.scrollIntoView();
    };
    page.classList.add("is-tabbed");
    window.addEventListener("hashchange", show);
    show();
  }

  const panel = page.querySelector("[data-gameday-manage]");
  const dialog = page.querySelector("#deleteModal");
  if (dialog) {
    // While the dialog fades in, the focus is still in the panel below and
    // Escape would close that. Without the fade it is shown at once, and with
    // the focus inside, keys reach the dialog. Bootstrap returns the focus.
    dialog.classList.remove("fade");
    dialog.addEventListener("shown.bs.modal", () => {
      dialog.querySelector("#cancelDelete").focus();
    });
  }

  // Opening the delete dialog switches off Bootstrap's focus trap of the panel
  // below it (5.3 has one listener for all traps), so Tab is kept inside here.
  panel?.addEventListener("keydown", (event) => {
    if (event.key !== "Tab") return;
    const controls = panel.querySelectorAll("a[href], button");
    const edge = event.shiftKey ? controls[0] : controls[controls.length - 1];
    if (document.activeElement !== edge) return;
    event.preventDefault();
    (event.shiftKey ? controls[controls.length - 1] : controls[0]).focus();
  });
})();
