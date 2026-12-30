# i18n String Inventory

Regenerate with: `python3 scripts/i18n_inventory.py --root . --format markdown --output docs/topics/guides/i18n-inventory.md`.

Counts are heuristic candidate strings, not a reviewed translation catalog. Frontend and template candidates are filtered to drop code-like literals; Python candidates remain unfiltered because backend error messages can be lowercase English. The scanner skips dot-directories, generated bundles, Python tests, __tests__ and *.test.* files, the top-level tests/ and hardening/ trees, migrations, and generated API declarations; handcrafted assets under `static/` are included. It does not parse JavaScript/TypeScript fully, so nested template literals, expressions and generated-code boundaries may still produce false positives or misses.

## Summary

| App | Area | Strings | Top files |
| --- | --- | ---: | --- |
| `access` | frontend | 1 | `access/templates/access/invite_accept.html` (1) |
| `access` | python | 3 | `access/models/audit.py` (3) |
| `access` | template | 177 | `access/templates/access/roles_scope.html` (70), `access/templates/access/audit.html` (27), `access/templates/access/my_access.html` (16), `access/templates/access/inbox.html` (14), `access/templates/access/invite_accept.html` (14) |
| `dbaccess` | frontend | 1 | `dbaccess/templates/dbaccess/request_form.html` (1) |
| `dbaccess` | template | 23 | `dbaccess/templates/dbaccess/request_reveal.html` (8), `dbaccess/templates/dbaccess/_privileges.html` (3), `dbaccess/templates/dbaccess/_tables.html` (3), `dbaccess/templates/dbaccess/request_detail.html` (3), `dbaccess/templates/dbaccess/request_form.html` (2) |
| `docs` | frontend | 91 | `docs/topics/testing/matchday-journey/journey.js` (91) |
| `gameday_designer` | frontend | 2102 | `gameday_designer/src/api/gamedayApi.shared.ts` (102), `gameday_designer/src/components/GamedayMetadataAccordion.tsx` (89), `gameday_designer/src/components/list/GameTable.tsx` (89), `gameday_designer/src/components/list/StageSection.tsx` (82), `gameday_designer/src/utils/progressionSimulator.ts` (65) |
| `gameday_designer` | python | 13 | `gameday_designer/views_templates.py` (6), `gameday_designer/serializers.py` (3), `gameday_designer/views_swiss.py` (3), `gameday_designer/apps.py` (1) |
| `gameday_designer` | template | 2 | `gameday_designer/index.html` (2) |
| `gamedays` | frontend | 53 | `gamedays/static/venues/venue_map.js` (36), `gamedays/templates/gamedays/wizard_form/gameinfos.html` (12), `gamedays/templates/gamedays/dashboard/calendar.html` (2), `gamedays/templates/gamedays/gameday_form.html` (2), `gamedays/templates/gamedays/statistics/league_statistics.html` (1) |
| `gamedays` | python | 37 | `gamedays/api/snapshot_schema.py` (37) |
| `gamedays` | template | 29 | `gamedays/templates/registration/login.html` (8), `gamedays/templates/gamedays/gameday_list.html` (5), `gamedays/templates/gamedays/dashboard/past.html` (2), `gamedays/templates/gamedays/gameday_form.html` (2), `gamedays/templates/gamedays/games/game_detail.html` (2) |
| `help_chat` | frontend | 106 | `help_chat/src/ChatWidget.jsx` (83), `help_chat/src/markdown.jsx` (6), `help_chat/src/api.js` (5), `help_chat/src/attachments.js` (5), `help_chat/eslint.config.mjs` (3) |
| `help_chat` | template | 1 | `help_chat/index.html` (1) |
| `home` | template | 1 | `home/templates/home/partials/card.html` (1) |
| `journey_dashboard` | frontend | 630 | `journey_dashboard/src/components/RosterManagementMetrics.tsx` (114), `journey_dashboard/src/components/ClubManagementMetrics.tsx` (85), `journey_dashboard/src/components/UserJourneys.tsx` (59), `journey_dashboard/src/components/OfficialsSelfServiceMetrics.tsx` (58), `journey_dashboard/src/utils/api.shared.ts` (49) |
| `journey_dashboard` | template | 2 | `journey_dashboard/index.html` (2) |
| `league_manager` | frontend | 21 | `league_manager/templates/includes/organization_website_json_ld.html` (7), `league_manager/static/league_manager/js/live_nav.js` (6), `league_manager/templates/base.html` (5), `league_manager/templates/partials/delete_modal.html` (3) |
| `league_manager` | python | 19 | `league_manager/chat_agent/views.py` (16), `league_manager/middleware/db_guard.py` (1), `league_manager/urls.py` (1), `league_manager/views.py` (1) |
| `league_manager` | template | 17 | `league_manager/templates/includes/league_boot.html` (3), `league_manager/templates/help/topic.html` (2), `league_manager/templates/includes/site_header.html` (2), `league_manager/templates/404.html` (1), `league_manager/templates/base.html` (1) |
| `league_table` | template | 11 | `league_table/templates/leaguetable/league_table.html` (11) |
| `liveticker` | frontend | 414 | `liveticker/src/v2/eventTypes.ts` (52), `liveticker/src/v2/components/NotificationPreferences.tsx` (41), `liveticker/src/v2/icons.tsx` (27), `liveticker/src/v2/components/GamedaySection.tsx` (21), `liveticker/src/v2/components/Scoreboard.tsx` (21) |
| `liveticker` | python | 4 | `liveticker/views.py` (4) |
| `liveticker` | template | 12 | `liveticker/static/liveticker/v2/offline.html` (5), `liveticker/templates/liveticker/v2.html` (3), `liveticker/v2.html` (2), `liveticker/static/liveticker/v2/app-shell.html` (1), `liveticker/templates/liveticker/swiss_standings.html` (1) |
| `matchreport` | python | 2 | `matchreport/views.py` (2) |
| `matchreport` | template | 3 | `matchreport/templates/matchreport/gameday_list.html` (1), `matchreport/templates/matchreport/print/_game_sheet.html` (1), `matchreport/templates/matchreport/print/_gameday_sheet.html` (1) |
| `officials` | frontend | 137 | `officials/templates/officials/gameofficial_import_upload.html` (129), `officials/static/officials/js/all_teams_search.js` (3), `officials/templates/officials/officials_list.html` (3), `officials/static/officials/js/statistics_toggle.js` (1), `officials/templates/officials/moodle_report.html` (1) |
| `officials` | python | 1 | `officials/course_signup_views.py` (1) |
| `officials` | template | 20 | `officials/templates/officials/officials_list.html` (5), `officials/templates/officials/_statistics_table.html` (4), `officials/templates/officials/profile_gamelist.html` (2), `officials/templates/officials/game_officials_list_gameday.html` (1), `officials/templates/officials/game_officials_list_row_actions.html` (1) |
| `omnisearch` | frontend | 79 | `omnisearch/src/Omnisearch.tsx` (62), `omnisearch/eslint.config.mjs` (3), `omnisearch/src/csrf.ts` (3), `omnisearch/vite.config.ts` (3), `omnisearch/src/api.ts` (2) |
| `omnisearch` | template | 2 | `omnisearch/index.html` (2) |
| `packages` | frontend | 221 | `packages/ls-client/src/vocabulary.ts` (45), `packages/ls-client/src/vocabulary.contract.ts` (44), `packages/ls-client/scripts/generate-vocabulary.mjs` (22), `packages/ls-client/eslint/apiTypes.mjs` (18), `packages/ls-i18n/scripts/check-parity.mjs` (18) |
| `passcheck` | frontend | 246 | `passcheck/src/components/NavigationBar.tsx` (55), `passcheck/src/components/RosterOverview.tsx` (54), `passcheck/src/components/PlayerModal.tsx` (32), `passcheck/src/components/SidelineModal.tsx` (15), `passcheck/src/utils/api.shared.ts` (13) |
| `passcheck` | template | 4 | `passcheck/index.html` (2), `passcheck/public/index.html` (2) |
| `root` | frontend | 15 | `load-test-k6.js` (15) |
| `roster` | frontend | 3 | `roster/templates/roster/forms/playerlist_form.html` (3) |
| `roster` | python | 7 | `roster/forms.py` (7) |
| `roster` | template | 147 | `roster/templates/roster/season_carryover.html` (23), `roster/templates/roster/pass_number_decide.html` (19), `roster/templates/roster/import_preview.html` (18), `roster/templates/roster/playerlist_transfer_list.html` (18), `roster/templates/roster/forms/playerlist_transfer_form.html` (16) |
| `scorecard_v2` | frontend | 2196 | `scorecard_v2/src/screens/GameSetup.tsx` (114), `scorecard_v2/src/components/sheets/SeriesSheet.tsx` (84), `scorecard_v2/src/components/icons.tsx` (75), `scorecard_v2/src/screens/GameList.tsx` (72), `scorecard_v2/src/screens/tracking-flow/TrackingPanels.tsx` (68) |
| `scorecard_v2` | python | 2 | `scorecard_v2/views.py` (2) |
| `scorecard_v2` | template | 12 | `scorecard_v2/static/scorecard_v2/offline.en.html` (5), `scorecard_v2/static/scorecard_v2/offline.html` (5), `scorecard_v2/index.html` (1), `scorecard_v2/static/scorecard_v2/app-shell.html` (1) |
| `scripts` | frontend | 165 | `scripts/check_complexity_budget.mjs` (52), `scripts/check_props_budget.mjs` (48), `scripts/stage/e2e-game-test.js` (39), `scripts/stage/setup-gameday-for-today.js` (13), `scripts/stage/find-game-id.js` (9) |
| `share` | frontend | 176 | `share/src/generator/App.tsx` (52), `share/src/components/StandingsTable.tsx` (21), `share/src/components/TeamBlock.tsx` (21), `share/src/widget/App.tsx` (10), `share/src/lib/api.shared.ts` (9) |
| `teammanager` | frontend | 18 | `teammanager/static/teammanager/club_venue_map.js` (7), `teammanager/templates/club_detail.html` (5), `teammanager/templates/team_dashboard/_officials_tab.html` (3), `teammanager/templates/showAchievements.html` (1), `teammanager/templates/team_dashboard.html` (1) |
| `teammanager` | template | 16 | `teammanager/templates/club_detail.html` (6), `teammanager/templates/team_dashboard/_officials_tab.html` (5), `teammanager/templates/team_dashboard/_roster_tabs.html` (4), `teammanager/templates/showAchievements.html` (1) |

**Total candidate strings: 7242**
