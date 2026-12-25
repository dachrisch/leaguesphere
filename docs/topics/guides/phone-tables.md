# Tables on Phones / Tabellen auf dem Handy

Below 768 px a wide table must not push the page sideways. There are two ways; from
768 px up both look like any other Bootstrap table.

| Use | When | Markup |
|-----|------|--------|
| Entries / Einträge | lists people look things up in | `table-entries` on the table, see below |
| Scrolling / Scrollen | grids, forms and short tables | `<div class="table-responsive mb-3"><table class="table mb-0">` |

## Entries / Einträge

Each row becomes one entry: name on the left, the number that matters on the right, the
rest below with labels. It is pure CSS (`league_manager/static/league_manager/css/brand.css`,
"Phones: tables as entries"), no JavaScript.

```html
<table class="table table-hover table-entries" role="table">
  <thead role="rowgroup">
    <tr role="row">
      <th scope="col" role="columnheader" class="entry-hide">#</th>
      <th scope="col" role="columnheader">Name</th>
      <th scope="col" role="columnheader">Team</th>
      <th scope="col" role="columnheader">Gesamt</th>
    </tr>
  </thead>
  <tbody role="rowgroup">
    <tr role="row">
      <th scope="row" role="rowheader" class="entry-hide" data-label="#">17</th>
      <td role="rowheader" class="entry-title" data-label="Name">Alex Berger</td>
      <td role="cell" data-label="Team">Walldorf Wanderers</td>
      <td role="cell" class="entry-main" data-label="Gesamt">15</td>
    </tr>
  </tbody>
</table>
```

- `data-label` repeats the column header: use the same translation key.
- The `role` attributes are required. Without `display: table` browsers drop the table
  semantics, and screen readers read the header cells, not the visible labels.

| Class on a cell | On phones |
|-----------------|-----------|
| none | label and value on a line of their own |
| `entry-title` | first line, bold; exactly one per row, before `entry-main` in the markup |
| `entry-main` | large, top right, label below; at most one per row, a short value |
| `entry-inline` | label and value share a line with the next `entry-inline` cells |
| `entry-actions` | buttons in a row of their own at the end, 44 px high |
| `entry-blank` | not visible, still read out; set it when the value is empty or 0 |
| `entry-hide` | gone, so set it on the header, too; only for bare ids and repeated data |
| `entry-empty` | the `colspan` cell that says there is no data |

**Order:** the lines follow the markup; only `entry-title` and `entry-main` move to the front.
Do not reorder the other lines with CSS: tab key and screen readers follow the markup, so they
would jump. Links in columns before the title (gameday and team in "Alle Einsätze") still come
before the name on the tab key; only another column order on the desktop would change that.
Keep `entry-actions` last in the markup.

**Tooltips** in the header are lost on phones. Repeat their texts in a
`<details class="d-md-none d-print-none">` right above the table, as in
`officials/_statistics_table.html`.

**Text only for phones** gets `d-md-none d-print-none`: a printed page is narrower than 768 px.

**Tests:** add the page to `CASES` in `league_manager/tests/table_entries.py` with ordinary,
long and sparse rows. `test_table_entries.py` checks labels and roles,
`e2e/test_table_entries.py` sizes, contrast and overflow in the browser.

## Scrolling / Scrollen

Move the bottom margin from the table to the wrapper as shown, so the spacing stays the
same. If the table holds Select2 fields, add `position-relative` to the wrapper: their
hidden originals are positioned absolutely and would widen the page otherwise.
