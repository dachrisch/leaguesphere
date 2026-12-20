# i18n String Inventory

Regenerate with: `python3 scripts/i18n_inventory.py --root . --format markdown --output docs/topics/guides/i18n-inventory.md`.

> Status snapshot: these counts describe the current checkout. The i18n extraction
> lanes shrink them as they merge; regenerate after a merge instead of editing the
> table by hand. Catalogs that only exist on unmerged branches are not represented.

Counts are heuristic candidate strings, not a reviewed translation catalog. Frontend and template candidates are filtered to drop code-like literals; Python candidates remain unfiltered because backend error messages can be lowercase English. The scanner skips dot-directories, generated bundles, Python tests, __tests__ and *.test.* files, the top-level tests/ and hardening/ trees, migrations, and generated API declarations; handcrafted assets under `static/` are included. It does not parse JavaScript/TypeScript fully, so nested template literals, expressions and generated-code boundaries may still produce false positives or misses.

## Summary

| App | Area | Strings | Top files |
| --- | --- | ---: | --- |
| `access` | frontend | 1 | `access/templates/access/invite_accept.html` (1) |
| `access` | python | 9 | `access/models/audit.py` (3), `access/views/invite.py` (2), `access/views/join.py` (2), `access/views/requests.py` (1), `access/views/roles.py` (1) |
| `access` | template | 133 | `access/templates/access/roles_scope.html` (43), `access/templates/access/my_access.html` (17), `access/templates/access/audit.html` (16), `access/templates/access/inbox.html` (14), `access/templates/access/invite_accept.html` (14) |
| `accounts` | python | 1 | `accounts/serializers.py` (1) |
| `dbaccess` | frontend | 1 | `dbaccess/templates/dbaccess/request_form.html` (1) |
| `dbaccess` | python | 18 | `dbaccess/forms.py` (7), `dbaccess/models.py` (5), `dbaccess/views.py` (5), `dbaccess/apps.py` (1) |
| `dbaccess` | template | 145 | `dbaccess/templates/dbaccess/request_detail.html` (45), `dbaccess/templates/dbaccess/request_reveal.html` (31), `dbaccess/templates/dbaccess/request_form.html` (28), `dbaccess/templates/dbaccess/request_list.html` (19), `dbaccess/templates/dbaccess/_state_badge.html` (9) |
| `gameday_designer` | frontend | 2069 | `gameday_designer/src/api/gamedayApi.shared.ts` (102), `gameday_designer/src/components/list/GameTable.tsx` (94), `gameday_designer/src/components/GamedayMetadataAccordion.tsx` (89), `gameday_designer/src/components/list/StageSection.tsx` (82), `gameday_designer/src/components/ListDesignerApp.tsx` (70) |
| `gameday_designer` | python | 13 | `gameday_designer/views_templates.py` (6), `gameday_designer/serializers.py` (3), `gameday_designer/views_swiss.py` (3), `gameday_designer/apps.py` (1) |
| `gameday_designer` | template | 2 | `gameday_designer/index.html` (2) |
| `gamedays` | frontend | 21 | `gamedays/templates/gamedays/wizard_form/gameinfos.html` (15), `gamedays/templates/gamedays/gameday_detail.html` (4), `gamedays/templates/gamedays/gameday_form.html` (2) |
| `gamedays` | python | 43 | `gamedays/forms.py` (13), `gamedays/api/gameday_views.py` (9), `gamedays/api/game_views.py` (6), `gamedays/api/write_guards.py` (4), `gamedays/api/game_device_views.py` (3) |
| `gamedays` | template | 194 | `gamedays/templates/gamedays/gameday_detail.html` (37), `gamedays/templates/gamedays/statistics/league_statistics.html` (24), `gamedays/templates/gamedays/wizard_form/gameinfos.html` (22), `gamedays/templates/gamedays/season/league_setup.html` (20), `gamedays/templates/registration/login.html` (19) |
| `gameevents` | python | 13 | `gameevents/api/serializers.py` (10), `gameevents/api/views.py` (2), `gameevents/apps.py` (1) |
| `help_chat` | frontend | 102 | `help_chat/src/ChatWidget.jsx` (82), `help_chat/src/markdown.jsx` (6), `help_chat/src/api.js` (5), `help_chat/src/attachments.js` (5), `help_chat/eslint.config.mjs` (2) |
| `help_chat` | template | 1 | `help_chat/index.html` (1) |
| `home` | python | 3 | `home/service/cards/builders.py` (3) |
| `home` | template | 3 | `home/templates/home/partials/card.html` (2), `home/templates/home/home.html` (1) |
| `journey` | python | 4 | `journey/views.py` (2), `journey/api/creation_stats.py` (1), `journey/serializers.py` (1) |
| `journey_dashboard` | frontend | 305 | `journey_dashboard/src/components/UserJourneys.tsx` (59), `journey_dashboard/src/utils/api.shared.ts` (38), `journey_dashboard/src/components/AdoptionMetrics.tsx` (33), `journey_dashboard/src/components/GameCreationStats.tsx` (29), `journey_dashboard/src/components/LeagueAdoptionBreakdown.tsx` (25) |
| `journey_dashboard` | template | 2 | `journey_dashboard/index.html` (2) |
| `league_manager` | frontend | 21 | `league_manager/templates/includes/organization_website_json_ld.html` (7), `league_manager/templates/base.html` (5), `league_manager/templates/partials/delete_modal.html` (5), `league_manager/static/league_manager/js/live_nav.js` (4) |
| `league_manager` | python | 27 | `league_manager/chat_agent/views.py` (16), `league_manager/models.py` (5), `league_manager/chat_agent/paths.py` (3), `league_manager/middleware/db_guard.py` (1), `league_manager/urls.py` (1) |
| `league_manager` | template | 83 | `league_manager/templates/demo/demo_info.html` (14), `league_manager/templates/includes/site_header.html` (11), `league_manager/templates/team/team_navigation.html` (7), `league_manager/templates/403.html` (5), `league_manager/templates/base.html` (5) |
| `league_table` | frontend | 4 | `league_table/templates/leaguetable/all_schedules_list.html` (4) |
| `league_table` | python | 19 | `league_table/models.py` (18), `league_table/api/views.py` (1) |
| `league_table` | template | 38 | `league_table/templates/leaguetable/league_table.html` (31), `league_table/templates/leaguetable/all_schedules_list.html` (4), `league_table/templates/leaguetable/overview_table.html` (3) |
| `liveticker` | frontend | 242 | `liveticker/src/v2/components/GamedaySection.tsx` (29), `liveticker/src/v2/eventTypes.ts` (29), `liveticker/src/v2/format.ts` (21), `liveticker/src/v2/components/EventList.tsx` (17), `liveticker/src/v2/components/Scoreboard.tsx` (17) |
| `liveticker` | template | 17 | `liveticker/templates/liveticker/swiss_standings.html` (8), `liveticker/index.html` (2), `liveticker/public/index.html` (2), `liveticker/templates/liveticker/v2.html` (2), `liveticker/v2.html` (2) |
| `matchreport` | frontend | 4 | `matchreport/templates/matchreport/gameday_detail.html` (4) |
| `matchreport` | python | 3 | `matchreport/views.py` (2), `matchreport/apps.py` (1) |
| `matchreport` | template | 41 | `matchreport/templates/matchreport/gameday_detail.html` (28), `matchreport/templates/matchreport/gameday_list.html` (13) |
| `officials` | frontend | 176 | `officials/templates/officials/gameofficial_import_upload.html` (171), `officials/static/officials/js/all_teams_search.js` (3), `officials/static/officials/js/statistics_toggle.js` (1), `officials/templates/officials/moodle_report.html` (1) |
| `officials` | python | 62 | `officials/forms_selfservice.py` (15), `officials/forms.py` (9), `officials/api/views.py` (8), `officials/models.py` (7), `officials/selfservice/views/external.py` (6) |
| `officials` | template | 300 | `officials/templates/officials/profile_gamelist.html` (47), `officials/templates/officials/game_officials_list.html` (26), `officials/templates/officials/officials_list.html` (26), `officials/templates/officials/selfservice/external_multi_form.html` (21), `officials/templates/officials/selfservice/delete_confirm.html` (17) |
| `packages` | frontend | 196 | `packages/ls-client/src/vocabulary.contract.ts` (44), `packages/ls-client/src/vocabulary.ts` (44), `packages/ls-client/eslint/apiTypes.mjs` (18), `packages/ls-client/scripts/generate-vocabulary.mjs` (18), `packages/ls-client/src/permissions.ts` (16) |
| `passcheck` | frontend | 134 | `passcheck/src/components/RosterOverview.tsx` (41), `passcheck/src/components/PlayerModal.tsx` (24), `passcheck/src/components/GameOverview.tsx` (12), `passcheck/src/utils/api.shared.ts` (12), `passcheck/src/utils/validation.ts` (11) |
| `passcheck` | python | 2 | `passcheck/service/eligibility_validation.py` (2) |
| `passcheck` | template | 8 | `passcheck/index.html` (2), `passcheck/public/index.html` (2), `passcheck/templates/passcheck/index.html` (2), `passcheck/templates/passcheck/team-not-existent.html` (2) |
| `root` | frontend | 15 | `load-test-k6.js` (15) |
| `roster` | frontend | 3 | `roster/templates/roster/forms/playerlist_form.html` (3) |
| `roster` | python | 7 | `roster/forms.py` (7) |
| `roster` | template | 222 | `roster/templates/roster/roster_list.html` (59), `roster/templates/roster/season_carryover.html` (23), `roster/templates/roster/pass_number_decide.html` (19), `roster/templates/roster/import_preview.html` (18), `roster/templates/roster/playerlist_transfer_list.html` (18) |
| `scorecard` | frontend | 274 | `scorecard/src/components/scorecard/Officials.jsx` (26), `scorecard/src/components/scorecard/Details.jsx` (17), `scorecard/src/components/scorecard/Finalize.jsx` (17), `scorecard/src/components/scorecard/Timeout.jsx` (13), `scorecard/src/components/scorecard/Halftime.jsx` (12) |
| `scorecard` | template | 5 | `scorecard/index.html` (2), `scorecard/public/index.html` (2), `scorecard/templates/scorecard/index.html` (1) |
| `scorecard_v2` | frontend | 1972 | `scorecard_v2/src/screens/GameSetup.tsx` (110), `scorecard_v2/src/components/sheets/SeriesSheet.tsx` (77), `scorecard_v2/src/screens/tracking-flow/TrackingPanels.tsx` (68), `scorecard_v2/src/screens/GameList.tsx` (66), `scorecard_v2/src/components/sheets/EditSheet.tsx` (62) |
| `scorecard_v2` | python | 2 | `scorecard_v2/views.py` (2) |
| `scorecard_v2` | template | 8 | `scorecard_v2/static/scorecard_v2/offline.html` (5), `scorecard_v2/index.html` (1), `scorecard_v2/static/scorecard_v2/app-shell.html` (1), `scorecard_v2/templates/scorecard_v2/index.html` (1) |
| `scripts` | frontend | 165 | `scripts/check_complexity_budget.mjs` (52), `scripts/check_props_budget.mjs` (48), `scripts/stage/e2e-game-test.js` (39), `scripts/stage/setup-gameday-for-today.js` (13), `scripts/stage/find-game-id.js` (9) |
| `share` | frontend | 158 | `share/src/generator/App.tsx` (50), `share/src/components/TeamBlock.tsx` (22), `share/src/components/StandingsTable.tsx` (15), `share/src/widget/App.tsx` (10), `share/src/lib/api.shared.ts` (9) |
| `share` | template | 2 | `share/templates/share/generator.html` (1), `share/templates/share/widget.html` (1) |
| `teammanager` | frontend | 1 | `teammanager/templates/showAchievements.html` (1) |
| `teammanager` | python | 2 | `teammanager/views.py` (2) |
| `teammanager` | template | 39 | `teammanager/templates/uploadplayerscsv.html` (12), `teammanager/templates/Teamdetail.html` (9), `teammanager/templates/showAchievements.html` (6), `teammanager/templates/showTeams.html` (5), `teammanager/templates/createTeam.html` (2) |

**Total candidate strings: 7197**
