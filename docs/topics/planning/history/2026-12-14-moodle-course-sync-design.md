# Moodle license course sign-ups: design

Status: approved and built (#3077), checked on staging against offd.de on
2026-12-15 (#3086). Findings: one-day courses have `enddate` 0 in Moodle, so
the course day is read from the course name (`dd.mm.yyyy`), then the short
name; the staging token may not call `core_webservice_get_site_info`; Moodle
returns no sign-up date. The sync and probe use a read-only client that only
allows the four reading functions (`MoodleApi(read_only=True)`); the Moodle
Report keeps the write-capable client.

## Intent

A Landesverband referee coordinator assigns officials to license courses by
hand in another system (GameDay). They want the existing list of their
Landesverband's officials to show who signed up for a license course in Moodle,
and if possible when.

Two parts: the **sync** copies sign-ups from Moodle into LeagueSphere, the
**display** adds them to the existing list and its download.

Newcomers who are not on the list today are not needed there: the coordinator
may add them in GameDay, but does not know whether they want to officiate.

## Goals

- A staff member picks a year and starts a sync of that year's courses.
- Every participant with the student role is stored, with or without a license or exam.
- Moodle is only read. The sync never writes to Moodle and never changes
  officials or license history.

## Non-goals

- A list of people without a license (their sign-ups are stored, not shown).
- Any GameDay import, export format or interface.
- Exam attempts and results.
- Creating officials. The Moodle Report keeps doing that.
- Automatic or scheduled syncs.
- Storing name, e-mail, team or Landesverband from Moodle.

## Data

One new model in `officials`, one row per course and participant:

| Field | Source |
|---|---|
| `external_id` | Moodle user id, text like `Official.external_id` |
| `course_id` | Moodle course id |
| `course_name` | course full name |
| `license_level` | F1 to F4, from the course category |
| `course_start_date` | course start date |
| `course_end_date` | the course day: Moodle's end date, or for one-day courses (Moodle sends none) the date in the course name; may be empty |
| `synced_at` | time of the sync |

Unique on (`course_id`, `external_id`).

There is no stored link to `Official`. Rows are matched on
`Official.external_id` (unique) when they are read, so a sign-up is linked as
soon as the official exists, without another sync. A row without a matching
official stays in the table and cannot be assigned to a Landesverband.

## Sync behaviour

1. Only staff with `officials.manage` can open the sync page, choose a year and
   submit (POST).
2. All courses are listed (`core_course_get_courses_by_field`). Kept are courses
   in a license category (F1 to F4) whose end date is in the chosen year
   (proposed). A course without an end date takes the year of its start date
   (proposed). Course 15, which the Moodle Report always includes, is also
   included when the chosen year is the current one (proposed).
3. For each kept course the participants are read
   (`core_enrol_get_enrolled_users`), asking only for id and roles
   (`userfields=id,roles`).
4. The rows of that course are replaced by the fetched list, so people who
   unenrolled disappear (proposed). Courses not returned by Moodle keep
   their rows.
5. The page reports courses synced, sign-ups stored, how many have no matching
   official, and which courses failed.

## Display

On the existing Landesverband page (`OfficialAssociationListView`):

- A column "Lizenzlehrgang": for each sign-up the level, course name and course
  day. Empty when there is no sign-up.
- Shown are courses whose course day is today or later (proposed), so finished
  courses do not mix with current sign-ups.
- The time of the last sync is shown above the table.
- Column and download follow the rule that reveals names and e-mails today
  (`officials.manage` or the Landesverband account). The public sees neither.
- A CSV download of the same table, with the official's id labelled
  "Lizenznummer".
- The new column and the download add no Moodle calls (the page already asks
  Moodle for e-mails); the added queries do not grow with the number of
  officials.

A course is always held on one day, so the course a person is in tells which
level and day they chose. The course day is the course end date, as the Moodle
Report uses it, or the start date when there is no end date.

"Wann" is read as the course date. The sign-up date is not expected to be
available from Moodle (to be confirmed).

## Errors

Moodle answers errors (bad token, missing permission) with a JSON object instead
of the expected data. The current course parsing would read that as "no
courses". The sync must treat it as a failure:

- course list fails: nothing changes, the page shows the Moodle error code;
- one course fails: its stored rows are kept, the other courses continue;
- timeouts are handled the same way.

The token must never appear in messages or logs.

## Constraints

The sync runs within one request. Each Moodle call may take up to 10 s and nginx
gives up after 60 s, so participants are read in parallel with a bounded thread
pool, as `MoodleService.update_licenses` does, with an overall time limit;
courses not reached are reported as failed.

## Testing

1. **Automated tests** with a mocked Moodle API, including the error cases and
   query counts.
2. **Fake Moodle for local use:** a small script in `officials/tests/` that answers the
   calls the sync makes with invented data, including a bad token, a failing
   course and a slow course. Local `.env` points `MOODLE_URL` at it, so the
   whole feature can be clicked through without offd.de. It accepts no writes.
3. **Read-only check against offd.de**, run from a developer machine with a
   token that stays out of the repository. It calls only the three reading
   functions (course list, participants, site info) and prints no personal data. Its findings correct the fake and the
   test data:

   - `core_webservice_get_site_info`: Moodle release and allowed functions;
   - that `userfields=id,roles` returns the roles;
   - whether courses of earlier years still exist with their participants;
   - the category, start date and end date of course 15 and of open courses;
   - whether course dates in Moodle are the real course day;
   - whether a sign-up date is available.

4. **Staging** for the final end-to-end run.

With a real token, do not open the Moodle Report locally or on staging: it
writes to real Moodle users.

## Delivery

Two pull requests: sync first, then display and download.

## Approaches considered

| Approach | Trade-off |
|---|---|
| **Separate sync into our database (chosen)** | New model and page; data is as old as the last sync. |
| Part of the Moodle Report | Less code, but reading sign-ups would also write license data. |
| Ask Moodle when the page opens | Always current, but slow, may time out, and no history. |

## Left to the builder

Model, URL and template names; where the menu entry sits; page wording (German).
