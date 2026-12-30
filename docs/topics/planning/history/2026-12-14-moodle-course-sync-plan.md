# Moodle License Course Sign-ups Implementation Plan

> **Status:** completed — archived 2026-12-30.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Staff sync license course sign-ups from Moodle; the Landesverband officials list and a CSV download show them with level and course day.

**Architecture:** A read-only sync service stores one row per course and Moodle user. Rows are matched to `Official.external_id` at read time. The list page reads the rows from the database.

**Tech Stack:** Django, `requests`, MariaDB (SQLite locally), pytest, server-rendered templates.

**Spec:** `docs/topics/planning/history/2026-12-14-moodle-course-sync-design.md`

## Global Constraints

- The sync calls only `core_course_get_courses_by_field` and `core_enrol_get_enrolled_users`. It never calls `update_user` and never changes `Official` or `OfficialLicenseHistory`.
- Participants are requested with `userfields=id,roles`; only role id `ApiParticipants.STUDENT_ROLE` (5) counts.
- No name, e-mail, team or Landesverband from Moodle is stored.
- `MOODLE_WSTOKEN` never appears in messages, logs or command output.
- Only staff (`officials.manage`) may start a sync.
- Request budget: 10 s per Moodle call, nginx 60 s; the sync gives up on unfinished courses after 45 s.
- UI text is German.
- Tests run locally with `DJANGO_SETTINGS_MODULE=league_manager.settings.test_sqlite uv run pytest <path>`; database tests assert query counts.
- Before each push: `black .`, `python3 scripts/check_scope_coverage.py`, `check_tenancy_coverage.py --root .`, `check_view_actions.py`, `check_i18n_backend.py`, `check_branch_coverage.py`, `check_source_size_budget.py`, `check_complexity_budget.py`, `check_query_assertions.py --base origin/master` (arguments as in `AGENTS.md`).
- Never commit to `master`; commit with `git commit -s`.

## Review Focus

1. Moodle returns participants without `roles` (missing permission): stored sign-ups must be kept and the course reported (Task 3).
2. A course timestamp at midnight German time must give that day, not the day before (Task 2).
3. A network error carries the request URL including the token: it must not reach the page or log (Task 2).
4. A CSV cell starting with `=`, `+`, `-` or `@` must not run as a formula (Task 7).
5. Moodle lists a user twice, or a sync is run twice: no duplicate rows, no error (Task 3).

---

# PR 1: Sync (branch `feat/moodle-course-sync`)

### Task 1: Model

**Files:**
- Modify: `officials/models.py`, `officials/admin.py`, `scripts/tenancy_matrix.txt`
- Create: `officials/migrations/0019_moodlecoursesignup.py`
- Test: `officials/tests/test_moodle_course_signup.py`

**Interfaces:**
- Produces: `MoodleCourseSignup(external_id: CharField(100, db_index), course_id: PositiveIntegerField, course_name: CharField(254), license_level: CharField(2), course_start_date: DateField(null), course_end_date: DateField(null), synced_at: DateTimeField)`, unique (`course_id`, `external_id`), property `course_day -> date | None` (end date, else start date).

- [ ] Write failing tests `test_course_day_prefers_end_date`, `test_course_day_falls_back_to_start_date`, `test_one_row_per_course_and_user` (second insert raises `IntegrityError`).
- [ ] Run them; expect failure on import.
- [ ] Add the model, `makemigrations officials`, register read-only in the admin, add the matrix row `officials.MoodleCourseSignup | global | non-public  # Moodle user id and course, no league`.
- [ ] Run tests and `check_tenancy_coverage.py --root .`; expect pass. Commit `feat(officials): store Moodle course sign-ups`.

### Task 2: Read methods on the Moodle API

**Files:**
- Modify: `officials/service/moodle/moodle_api.py`
- Test: `officials/tests/service/moodle/test_moodle_course_api.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) LicenseCourse(course_id: int, name: str, license_level: str, start_date: date | None, end_date: date | None)` with `course_day` as in Task 1.
  - `MoodleApi.list_license_courses(year: int, today: date) -> list[LicenseCourse]`
  - `MoodleApi.get_course_student_ids(course_id: int) -> list[str]` (distinct, POST with `options[0][name]=userfields`, `options[0][value]=id,roles`)
  - both raise `MoodleApiException`; German text that reaches the page is wrapped in `gettext`; the message holds only the Moodle `errorcode`, `keine Rollen geliefert`, or the exception class name.

Rules: a course counts when its category maps to F1–F4 (`ApiCourse._map_category_to_license_id`) and `course_day.year == year`; course 15 is F1 and also counts when `year == today.year`. Timestamp `0` means no date. Dates are converted in `Europe/Berlin`. Do not use `ApiCourse.is_relevant`.

- [ ] Write failing tests with `requests.get`/`requests.post` patched:
  - `test_lists_only_license_categories_of_the_year`
  - `test_course_without_end_date_uses_start_date`
  - `test_course_15_included_for_current_year_only`
  - `test_midnight_berlin_keeps_the_day`: `enddate` of `2027-01-17 00:00+01:00` gives `date(2027, 1, 17)`
  - `test_error_object_raises_with_errorcode` (both methods, `invalidtoken`)
  - `test_returns_distinct_student_ids_only`
  - `test_participants_without_roles_raise`
  - `test_network_error_does_not_leak_token`: `requests.ConnectionError("...wstoken=SECRET")` gives a `MoodleApiException` whose string and `__context__` rendering do not contain `SECRET` (`raise ... from None`)
- [ ] Run; expect failures. Implement. Run; expect pass. Commit `feat(officials): read license courses and participants`.

### Task 3: Sync service

**Files:**
- Create: `officials/service/moodle/course_signup_sync.py`
- Test: `officials/tests/service/moodle/test_course_signup_sync.py`

**Interfaces:**
- Consumes: Task 1 model, Task 2 methods.
- Produces:
  - `@dataclass(frozen=True) FailedCourse(course_id: int, name: str, reason: str)`
  - `@dataclass(frozen=True) SyncResult(courses_synced: int, signups_stored: int, unmatched_signups: int, failed_courses: list[FailedCourse])`
  - `sync_course_signups(year: int, *, api: MoodleApi | None = None, today: date | None = None, time_budget: float = 45) -> SyncResult`

HTTP calls run in a `ThreadPoolExecutor(max_workers=10)`; database writes happen in the calling thread. Each successful course is replaced inside `transaction.atomic`. Courses unfinished after `time_budget` are failed with reason `gettext("Zeitlimit")` (`shutdown(wait=False, cancel_futures=True)`). A failing course list raises `MoodleApiException` before any write.

- [ ] Write failing tests with a fake `api` object:
  - `test_stores_signups_and_counts_unmatched`
  - `test_resync_removes_unenrolled_and_adds_no_duplicates`
  - `test_course_not_returned_keeps_rows`
  - `test_failed_course_keeps_rows_others_continue` (includes `keine Rollen geliefert`)
  - `test_course_list_failure_changes_nothing`
  - `test_slow_course_is_reported_as_timeout` (`time_budget=0.1`)
  - `test_never_updates_users_or_officials`
- [ ] Run; expect failures. Implement. Run; expect pass. Commit `feat(officials): sync course sign-ups from Moodle`.

### Task 4: Staff sync page

**Files:**
- Create: `officials/course_signup_views.py`, `officials/templates/officials/course_signup_sync.html`
- Modify: `officials/urls.py`, `officials/menu.py`
- Test: `officials/tests/test_course_signup_sync_view.py`

**Interfaces:**
- Consumes: `sync_course_signups`.
- Produces: `CourseSignupSyncView(OfficialsManageMixin, View)` at `moodle-courses/sync/`, name `OFFICIALS_COURSE_SIGNUP_SYNC = "view-officials-course-signup-sync"`.

GET shows a year select (current year −2 to +1, current preselected). POST (CSRF) accepts only those years and shows the four result figures. Menu entry `Moodle Kurse synchronisieren` next to `Moodle Report`, same condition.

- [ ] Write failing tests: anonymous redirects to login; non-staff, `offd` and an association account get 403; GET calls no sync; staff POST calls it with the chosen year and shows the result; invalid year returns 400 without a sync; `MoodleApiException` shows the error code and status 200.
- [ ] Run; expect failures. Implement. Run tests, `check_view_actions.py`, `check_i18n_backend.py`; expect pass. Commit `feat(officials): staff page to sync Moodle courses`.

### Task 5: Fake Moodle and read-only check

**Files:**
- Create: `officials/tests/fake_moodle.py`, `officials/management/commands/moodle_probe.py`
- Test: `officials/tests/test_fake_moodle.py`, `officials/tests/management/test_moodle_probe.py`
- Modify: `officials/AGENTS.md`

**Interfaces:**
- Produces: `python -m officials.tests.fake_moodle --port 8099` (stdlib `http.server`, bound to 127.0.0.1) and `manage.py moodle_probe [--course ID]`.

The fake serves invented courses for last, current and next year. Token `fake-bad-token` gives `invalidtoken`; course 902 gives an error object; course 903 sleeps 15 s; any other function gives `accessexception`.

The probe prints the Moodle release, the function names the token allows, per course: id, category, start and end date, and for one course: participant count, returned field names and whether `roles` and any enrolment date are present. It prints no user values.

- [ ] Write failing tests: a sync against the running fake with `time_budget=1` stores sign-ups and reports 902 and 903 as failed; `core_user_update_users` is refused; the probe output contains neither a participant id, a name, nor the token.
- [ ] Run; expect failures. Implement. Run; expect pass.
- [ ] Click through locally: start the fake, set `MOODLE_URL=http://127.0.0.1:8099` and any token in `.env`, run the sync for the current year.
- [ ] Document both commands in `officials/AGENTS.md`, with the warning that `moodle-report/` writes to Moodle. Commit, open PR 1.

### Gate before releasing: check against offd.de

- [ ] Ask the offd.de admin for a restricted token: a custom external service with `Authorised users only`, holding only `core_course_get_courses_by_field`, `core_enrol_get_enrolled_users` and `core_webservice_get_site_info`; a dedicated user with a minimal role including `webservice/rest:use`; the token created under `Manage tokens` with an IP restriction and `Valid until`.
- [ ] Check that hidden courses are listed: without `moodle/course:viewhiddencourses` Moodle leaves them out.
- [ ] With that token in a local `.env`, run `manage.py moodle_probe`. Do not open `moodle-report/`.
- [ ] Confirm: functions allowed; `roles` returned with `userfields=id,roles`; course end date is the course day; category and dates of course 15; earlier years still present.
- [ ] Correct the fake, tests and code where reality differs.
- [ ] Run the sync once on staging.

---

# PR 2: Display and download (branch `feat/moodle-course-display`, stacked on PR 1)

### Task 6: Column on the Landesverband list

**Files:**
- Create: `officials/service/course_signups.py`
- Modify: `officials/views.py` (`OfficialAssociationListView`), `officials/templates/officials/association_list.html`
- Test: `officials/tests/test_association_course_column.py`

**Interfaces:**
- Produces:
  - `upcoming_signups_by_external_id(external_ids: list[str], today: date) -> dict[str, list[MoodleCourseSignup]]` (one query: `annotate(day=Coalesce("course_end_date", "course_start_date")).filter(day__gte=today).order_by("day")`, because the `course_day` property is not usable in the ORM; rows without a day drop out)
  - `last_course_sync() -> datetime | None`
  - `association_officials(abbr: str, year: int) -> QuerySet[Official]`, the current queryset moved unchanged

Column `Lizenzlehrgang`, one line per sign-up: `F2 – <course name> – 17.01.2027`. Above the table: `Stand: <date time>` or `Noch nie synchronisiert`. Column, line and download link appear only when the existing `is_staff` reveal is true.

- [ ] Write failing tests: staff and the association account see the line; anonymous and another association see no header and no course name; past courses are hidden, today's is shown; the query count with 10 officials equals the count with 1 (`assertNumQueries`).
- [ ] Run; expect failures. Implement. Run these and `test_personal_data_visibility.py`; expect pass. Commit `feat(officials): show license course sign-ups on the association list`.

### Task 7: CSV download

**Files:**
- Modify: `officials/course_signup_views.py`, `officials/urls.py`, `officials/templates/officials/association_list.html`, `officials/AGENTS.md`
- Test: `officials/tests/test_association_csv.py`

**Interfaces:**
- Consumes: Task 6 functions, `OfficialSerializer`.
- Produces: `OfficialAssociationCsvView(View)` at `<str:abbr>/list/csv/`, name `OFFICIALS_ASSOCIATION_CSV`, file `offizielle-<abbr>-<year>.csv`.

Semicolon separated, `utf-8-sig`. Header: `Lizenznummer;Team;Name;Lizenzstufe;Möchte pfeifen?;Gültig bis;E-Mail;Lizenzlehrgang`. `Lizenznummer` is `official.pk`; several sign-ups share one cell joined with `, `. Same reveal rule as the page.

- [ ] Write failing tests: staff and the association account get the header and rows; anonymous is redirected to login; other users get 403; a name `=HYPERLINK(1)` is written with a leading `'`; query count does not grow with officials.
- [ ] Run; expect failures. Implement. Run; expect pass. Commit `feat(officials): download the association list as CSV`. Open PR 2.
