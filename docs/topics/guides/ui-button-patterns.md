# UI Button Patterns / Button-Muster

Short convention for self-service forms (and any form that follows them).

## Roles / Rollen

The brand theme (`league_manager/static/league_manager/css/brand.css`) maps the
Bootstrap classes to four looks. Pick the class by what the button does:

| Role | Classes | Look |
|------|---------|------|
| Main action / Hauptaktion | `btn-primary`, `btn-success` | orange, navy text |
| Second action / Nebenaktion | `btn-secondary`, `btn-outline-*` (except `-danger` and `-light`), `btn-info`, `btn-warning`, `btn-light`, `btn-dark` | white, navy border |
| Second action on a dark surface / auf dunklem Grund | `btn-outline-light` | see-through, light border |
| Delete / Löschen | `btn-danger` with `type="submit"`, or in a `.modal-footer` | filled red, white text |
| Opens a delete dialog / Öffnet einen Löschdialog | `btn-danger` without submit, `btn-outline-danger` | white, red border |
| Link | `btn-link` | navy, underlined |

- At most **one orange button per form or task**; a page with several independent
  forms may have several. Prefer `btn-primary` for it and `btn-outline-primary` for
  the others.
- Buttons inside a `.table` repeat per row, so none of them is filled:
  `btn-primary`/`btn-success` look like a second action there (also the sign-up
  button of the officials sign-up list) and a submitting `btn-danger` stays
  outlined. Dropdown toggles are always second, too.
- A chosen option is navy with white text: `.active`, `.btn-check:checked`, or
  `btn-primary` with `aria-pressed="true"` (buttons) or `data-filter-active` (links).
- Colour never carries a status alone: `btn-success` and `btn-primary` look the
  same. Use a badge with text (`text-bg-success`, `text-bg-warning`, ...).
- Below 768 px buttons and fields are at least 48 px high, the `-sm` variants
  44 px. Exempt: accordion headers and tables in the gameday designer.
- Buttons in table rows on phones: [Tables on Phones](./phone-tables.md).

## Rule / Regel

1. **Primary action / Hauptaktion** — `Speichern`, `Einsatz nachtragen`, `Alle speichern`,
   `Einsatz übernehmen` — takes the full remaining width of the row (`w-100`
   inside a flex column that grows, or `col` next to the cancel button).
   `Abbrechen` keeps its natural size and uses `class="btn btn-outline-danger"`.
   Exception: next to a destructive submit (`btn-danger`) `Abbrechen` or `Zurück`
   is `btn-outline-secondary`, so only the button that deletes is red.
2. **One shared row / Eine gemeinsame Zeile** — the primary action and
   `Abbrechen` sit in the same row below the form body. Secondary actions such
   as `Weitere Zeile hinzufügen` stay in their own row **above** it.
3. No second primary button in the same row and no `btn-danger` for `Abbrechen`.

```html
<div class="d-grid gap-2">
  <button type="submit" class="btn btn-outline-secondary">Weitere Zeile hinzufügen</button>
</div>
<div class="d-flex align-items-center gap-2 mt-3">
  <button type="submit" class="btn btn-primary flex-grow-1">Alle speichern</button>
  <a class="btn btn-outline-danger" href="…">Abbrechen</a>
</div>
```

German UI copy is mandatory; keep the labels of the primary actions exactly as
listed above so they stay consistent across the pages.
