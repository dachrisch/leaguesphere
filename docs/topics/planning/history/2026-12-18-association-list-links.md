# Association List: Links, F4 Legend, Summary and Search — Implementation Plan

> **Status:** completed — archived 2026-12-30.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** On the Landesverband officials list, link each official to their profile and each team to its officials page, explain licence level F4, show summary numbers above the table and filter it as you type.

**Architecture:** Server-rendered Django only. The view adds `team_id` to the serialized rows (not to `OfficialSerializer`, which also feeds other pages), and the template renders the links. The summary is counted from those rows and the search runs in the browser. No model, API, CSV or query change.

**Tech Stack:** Django templates, gettext catalogs, pytest.

## Design (approved 2026-12-18)

Feedback on #3085:

> Kannst du das Team und den Offiziellen noch bitte verlinken. Team auf Teamseite und Offiziellen auf die Profilseite. Bedeutung der Lizenzstufen muss noch F4 ergänzt werden: hat grundlegende Regelkenntnisse

**Approaches for "Teamseite":**

| Option | Trade-off |
|---|---|
| Officials overview of the team (`view-officials-list-for-team`) — **chosen** | Public, has the team navigation (incl. Spieltage), already linked from other officials pages |
| Team management page (`teamdetail`) | Player list with English headings; 404 for visitors when the visibility restriction is on |

**Summary and search (added and approved 2026-12-18):**

```
84 - Offizielle                                   (existing heading)
Gültige Lizenz: 71      Teams mit Offiziellen: 14
F1: 6    F2: 18    F3: 29    F4: 18       Möchte pfeifen: 52
Für einen kommenden Lehrgang angemeldet: 23       (only with `reveals`)
[ Name, Team oder Lizenznummer suchen … ]   Angezeigt: 12 / 84
```

- Level counts include currently valid licences only; the list also holds last season's expired ones.
- Teams are those on the list, without "ohne Team".
- Sign-ups count officials **on this list** only. First-time participants cannot be attributed to an association (`MoodleCourseSignup` has none).
- The numbers stay association totals while the table is filtered.
- With masked names, visitors can search by team or licence number, not by full name.

**Translation status:** the list, the licence legend and the two link targets use gettext (except the "Officials" label of the team navigation); both `officials` catalogs are complete and match the code. Only German is offered (`LANGUAGES`), the English catalog is kept in step. Also still hard-coded: the CSV header and its "Ja"/"Nein". None of these is part of this work.

## Global Constraints

- DE legend line, verbatim: `F4: Person hat grundlegende Regelkenntnisse`
- EN legend line: `F4: person has basic rule knowledge`
- msgid: `officials.association.level_f4`, listed above F3 (the list runs lowest to highest)
- Links are shown to every visitor; the target pages mask names themselves
- Officials of the placeholder team `Official.OHNE_TEAM_ID` (213) get no team link
- `officials/views.py` is at 870 lines; the budget is 900, so the helper goes in the service module
- Commits are signed off (`git commit -s`), branch from `master`

## Review Focus

1. **Association account** (not staff): sees full names on the list, but the profile and team pages use a different rule (`_team_reveals`) and mask the same name while the officials RBAC area is off (with it on, `officials.manage` accounts read unmasked). Today's rule, not changed here; raised with the requester, check on stage.
2. **Official without a team** (213): plain text, no link (tested).
3. **Anonymous visitor:** link text stays masked (tested).

---

### Task 1: Links on the list

**Files:**
- Modify: `officials/service/course_signups.py`
- Modify: `officials/views.py` (`OfficialAssociationListView.get`)
- Modify: `officials/templates/officials/association_list.html` (team and name cells)
- Test: `officials/tests/test_association_links.py` (create)

**Interfaces:**
- Produces: `add_team_ids(rows, officials) -> None` — sets `row["team_id"]` to the official's `team_id`, or `None` for `Official.OHNE_TEAM_ID`; same shape as `add_course_signups`, no query.
- The view also puts `season = date.today().year` in the context.

- [ ] **Step 1: Branch**

`git switch -c feat/association-list-links master`

- [ ] **Step 2: Write the failing tests**

Build on `AssociationListFixture` from `officials/tests/test_association_course_column.py` (its `get()` and `login()`). Create one official with `OfficialFactory(first_name="Linked", last_name="Person", team=self.team, external_id="linked-1")` plus `OfficialLicenseHistoryFactory(license=OfficialLicense.objects.get(pk=1), official=official)`.

```python
def test_name_links_to_profile_of_current_season(self):
    # staff
    with self.assertNumQueries(8):
        content = self.get()
    url = reverse("view-officials-profile-gamelist",
                  kwargs={"pk": self.official.pk, "season": self.today.year})
    assert f'href="{url}"' in content

def test_team_links_to_team_officials_list(self):
    # staff
    url = reverse("view-officials-list-for-team", kwargs={"pk": self.team.pk})
    assert f'href="{url}"' in content

def test_ohne_team_is_not_linked(self):
    # team = placeholder_team()  (factories_officials); call it in the test class's
    # setUp BEFORE super().setUp(), or another team can take pk 213.
    # Official with that team, association=Association.objects.get(abbr="ABBR")
    # and a licence history, else the list query drops them.
    assert "Ohne Team" in content
    assert reverse("view-officials-list-for-team",
                   kwargs={"pk": Official.OHNE_TEAM_ID}) not in content

def test_anonymous_gets_links_and_no_full_name(self):
    with self.assertNumQueries(3):
        content = self.get()
    assert f'href="{profile_url}"' in content and f'href="{team_url}"' in content
    assert "Linked" not in content
```

Wrap every `get()` in `assertNumQueries` (8 staff, 3 anonymous, as the existing tests have it; the CI query-assertion check requires it).

- [ ] **Step 3: Run them and see them fail**

The suite needs compiled catalogs (`.mo` is not tracked):

```bash
for p in locale/*/LC_MESSAGES/django.po */locale/*/LC_MESSAGES/django.po; do msgfmt "$p" -o "${p%.po}.mo"; done
CIRCLECI=1 DJANGO_SETTINGS_MODULE=league_manager.settings.test_sqlite \
  .venv/bin/python -m pytest officials/tests/test_association_links.py -q
```

Expected: the link tests FAIL on the missing `href`.

- [ ] **Step 4: Implement `add_team_ids`, call it in the view for all visitors (outside `if reveals`), wrap the two cells**

Link text stays `official.team` / `official.name`. No link when `official.team_id` is empty.

- [ ] **Step 5: Run the tests** — same command. Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add docs/topics/planning officials/service/course_signups.py officials/views.py \
  officials/templates/officials/association_list.html officials/tests/test_association_links.py
git commit -s -m "feat(officials): link officials and teams on the association list"
```

### Task 2: F4 in the legend

**Files:**
- Modify: `officials/templates/officials/association_list.html` (legend)
- Modify: `officials/locale/de/LC_MESSAGES/django.po`, `officials/locale/en/LC_MESSAGES/django.po`
- Test: `officials/tests/test_association_links.py`

- [ ] **Step 1: Write the failing test**

```python
def test_legend_explains_f4_before_f3(self):
    with self.assertNumQueries(3):
        content = self.get()
    f4 = content.index("F4: Person hat grundlegende Regelkenntnisse")
    assert f4 < content.index("F3: Person besitzt Mechanics-Kenntnisse")
```

- [ ] **Step 2: Run it** (command of Task 1, Step 3). Expected: FAIL with `ValueError: substring not found`.

- [ ] **Step 3: Add the `<li>`, run `SECRET_KEY=x .venv/bin/python scripts/update_i18n_catalogs.py --app officials --no-compile`** (it places the msgid in source order), fill in both `msgstr`, then recompile with the `msgfmt` loop.

- [ ] **Step 4: Run the test file** (command of Task 1, Step 3). Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add officials/templates/officials/association_list.html officials/locale officials/tests/test_association_links.py
git commit -s -m "feat(officials): explain licence level F4 on the association list"
```

### Task 3: Summary above the table

**Files:**
- Create: `officials/service/association_summary.py`
- Modify: `officials/views.py`, `officials/templates/officials/association_list.html`, both `officials` `django.po`
- Test: `officials/tests/test_association_summary.py` (create)

**Interfaces:**
- Consumes: rows with `team_id` (Task 1) and, with `reveals`, `courses`; `LICENSE_LEVELS` and `license_rank()` from `officials.service.official_service`.
- Produces: `summarize_association(rows, *, with_signups: bool) -> dict` with keys `valid: int`, `levels: list[tuple[str, int]]` (F1 to F4, zeros included), `teams: int`, `wants_to_whistle: int`, `signed_up: int | None`. The view puts it in the context as `summary`, after `add_course_signups`.
- msgids `officials.association.summary_valid`, `summary_teams`, `summary_wants_to_whistle`, `summary_signed_up` (all with that prefix), German text as in the design sketch.

- [ ] **Step 1: Write the failing tests**

```python
def row(license, is_valid=True, team_id=1, wants=False, courses=()):
    return {"license": license, "is_valid": is_valid, "team_id": team_id,
            "wants_to_whistle": wants, "courses": list(courses)}

ROWS = [row("F2", wants=True, courses=["c"]), row("F2 2022", team_id=2),
        row("F4", is_valid=False, team_id=None)]

def test_counts_only_valid_licences_and_real_teams():
    assert summarize_association(ROWS, with_signups=True) == {
        "valid": 2, "levels": [("F1", 0), ("F2", 2), ("F3", 0), ("F4", 0)],
        "teams": 2, "wants_to_whistle": 1, "signed_up": 1}

def test_no_signup_number_without_permission():
    assert summarize_association(ROWS, with_signups=False)["signed_up"] is None
```

Render tests, on `AssociationListFixture`, each GET inside `assertNumQueries` (8 staff, 3 anonymous):

```python
def test_staff_sees_signup_number(self):
    assert "Für einen kommenden Lehrgang angemeldet" in content

def test_anonymous_sees_summary_without_signups(self):
    assert "Teams mit Offiziellen" in content
    assert "Für einen kommenden Lehrgang angemeldet" not in content
```

- [ ] **Step 2: Run them** (command of Task 1, Step 3, with this file). Expected: FAIL on the missing module.

- [ ] **Step 3: Implement the function, the context entry and the block under the heading.** Test `signed_up is not None` in the template so that 0 still shows. Regenerate the catalogs as in Task 2, Step 3.

- [ ] **Step 4: Run the tests.** Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add officials
git commit -s -m "feat(officials): summarize officials and licences on the association list"
```

### Task 4: Search box

**Files:**
- Create: `officials/static/officials/js/association_search.js`
- Modify: `officials/templates/officials/association_list.html`, both `officials` `django.po`
- Test: `officials/tests/test_association_links.py`

**Interfaces:**
- Markup the script reads: `input#official-search`, `span#official-search-shown`, and on every body row `data-search="{{ official.team }} {{ official.name }} {{ official.id }}"`.
- msgids `officials.association.search_placeholder` ("Name, Team oder Lizenznummer suchen …") and `officials.association.search_shown` ("Angezeigt").

- [ ] **Step 1: Write the failing test**

```python
def test_search_box_covers_team_name_and_number(self):
    with self.assertNumQueries(8):  # staff
        content = self.get()
    assert 'id="official-search"' in content
    assert f'data-search="{self.team.description} Linked Person {self.official.pk}"' in content
    assert "officials/js/association_search.js" in content
```

Take the expected name from the serializer's format if it differs from "Linked Person".

- [ ] **Step 2: Run it.** Expected: FAIL.

- [ ] **Step 3: Add the markup and the script**, following `officials/static/officials/js/all_teams_search.js`: trimmed, case-insensitive substring match (lower-case both sides in the script), hide other rows, update the shown count. Regenerate the catalogs.

- [ ] **Step 4: Run the test.** Expected: PASS.

- [ ] **Step 5: Check in a browser** (no JS test setup exists for these scripts): type part of a team, a name and a number; clear the box; all rows return and the count matches.

- [ ] **Step 6: Commit**

```bash
git add officials
git commit -s -m "feat(officials): filter the association list as you type"
```

### Task 5: Verify and open the PR

- [ ] **Step 1: Run all checks**

```bash
for p in locale/*/LC_MESSAGES/django.po */locale/*/LC_MESSAGES/django.po; do msgfmt "$p" -o "${p%.po}.mo"; done
CIRCLECI=1 DJANGO_SETTINGS_MODULE=league_manager.settings.test_sqlite \
  .venv/bin/python -m pytest officials -q --cov=officials --cov-branch --cov-report=json
python3 scripts/check_branch_coverage.py --coverage coverage.json --base origin/master --shard python-officials
SECRET_KEY=x .venv/bin/python scripts/update_i18n_catalogs.py --app officials --check
python3 scripts/check_po_catalogs.py
python3 scripts/check_i18n_backend.py --root .
python3 scripts/check_query_assertions.py --base origin/master
python3 scripts/check_source_size_budget.py --base origin/master
python3 scripts/check_scope_coverage.py
.venv/bin/black --check officials
```

Expected: all pass. Call the venv directly; `uv run` has hung on this Mac.

- [ ] **Step 2: PR and stage check**

Open the PR against `master`, deploy with `./container/deploy.sh stage` (ask first), and check as staff, anonymous and association account (Review Focus 1): both links, the F4 line, the numbers against the table, and the search.
