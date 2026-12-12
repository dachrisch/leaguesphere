# i18n String Inventory

Regenerate with: `python3 scripts/i18n_inventory.py --root . --format markdown --output docs/topics/guides/i18n-inventory.md`.

Counts are heuristic candidate strings, not a reviewed translation catalog. The scanner skips dot-directories, generated bundles, tests, migrations, and generated API declarations; handcrafted assets under `static/` are included. It does not parse JavaScript/TypeScript syntax fully, so comments, expressions, and generated-code boundaries may still produce false positives or misses.

## Summary

| App | Area | Strings | Top files |
| --- | --- | ---: | --- |
| `access` | python | 2 | `access/models/audit.py` (2) |
| `accounts` | python | 1 | `accounts/serializers.py` (1) |
| `dbaccess` | frontend | 8 | `dbaccess/templates/dbaccess/request_form.html` (8) |
| `dbaccess` | python | 18 | `dbaccess/forms.py` (7), `dbaccess/models.py` (5), `dbaccess/views.py` (5), `dbaccess/apps.py` (1) |
| `dbaccess` | template | 155 | `dbaccess/templates/dbaccess/request_detail.html` (47), `dbaccess/templates/dbaccess/request_reveal.html` (35), `dbaccess/templates/dbaccess/request_form.html` (30), `dbaccess/templates/dbaccess/request_list.html` (20), `dbaccess/templates/dbaccess/_state_badge.html` (9) |
| `gameday_designer` | frontend | 5749 | `gameday_designer/src/components/list/GameTable.tsx` (310), `gameday_designer/src/components/GamedayMetadataAccordion.tsx` (283), `gameday_designer/src/components/ListDesignerApp.tsx` (188), `gameday_designer/src/components/list/StageSection.tsx` (175), `gameday_designer/src/utils/progressionSimulator.ts` (174) |
| `gameday_designer` | python | 4 | `gameday_designer/serializers.py` (3), `gameday_designer/apps.py` (1) |
| `gameday_designer` | template | 2 | `gameday_designer/index.html` (2) |
| `gamedays` | frontend | 49 | `gamedays/templates/gamedays/wizard_form/gameinfos.html` (35), `gamedays/templates/gamedays/gameday_detail.html` (7), `gamedays/templates/gamedays/gameday_form.html` (7) |
| `gamedays` | python | 27 | `gamedays/forms.py` (13), `gamedays/api/write_guards.py` (4), `gamedays/models.py` (3), `gamedays/api/game_views.py` (2), `gamedays/season_rollover_views.py` (2) |
| `gamedays` | template | 210 | `gamedays/templates/gamedays/gameday_detail.html` (37), `gamedays/templates/gamedays/statistics/league_statistics.html` (24), `gamedays/templates/registration/login.html` (23), `gamedays/templates/gamedays/wizard_form/gameinfos.html` (22), `gamedays/templates/gamedays/season/league_setup.html` (20) |
| `gameevents` | python | 11 | `gameevents/api/serializers.py` (10), `gameevents/apps.py` (1) |
| `hardening` | frontend | 433 | `hardening/swiss.js` (142), `hardening/provoke-api.js` (104), `hardening/lifecycle.js` (98), `hardening/recon.js` (43), `hardening/lib.js` (28) |
| `help_chat` | frontend | 367 | `help_chat/src/ChatWidget.jsx` (257), `help_chat/src/markdown.jsx` (26), `help_chat/vite.config.js` (23), `help_chat/eslint.config.mjs` (18), `help_chat/src/config.js` (14) |
| `help_chat` | template | 1 | `help_chat/index.html` (1) |
| `home` | python | 3 | `home/service/cards/builders.py` (3) |
| `home` | template | 4 | `home/templates/home/partials/card.html` (3), `home/templates/home/home.html` (1) |
| `journey` | python | 2 | `journey/api/creation_stats.py` (1), `journey/serializers.py` (1) |
| `journey_dashboard` | frontend | 826 | `journey_dashboard/src/components/UserJourneys.tsx` (194), `journey_dashboard/src/components/AdoptionMetrics.tsx` (75), `journey_dashboard/src/components/LeagueAdoptionBreakdown.tsx` (74), `journey_dashboard/src/components/GameCreationStats.tsx` (68), `journey_dashboard/src/utils/api.shared.ts` (53) |
| `journey_dashboard` | template | 4 | `journey_dashboard/index.html` (2), `journey_dashboard/static/journey_dashboard/index.html` (2) |
| `league_manager` | frontend | 434 | `league_manager/static/league_manager/js/chat_agent.js` (386), `league_manager/templates/includes/organization_website_json_ld.html` (17), `league_manager/templates/partials/delete_modal.html` (12), `league_manager/static/league_manager/js/live_nav.js` (11), `league_manager/templates/base.html` (6) |
| `league_manager` | python | 27 | `league_manager/chat_agent/views.py` (16), `league_manager/models.py` (5), `league_manager/chat_agent/paths.py` (3), `league_manager/middleware/db_guard.py` (1), `league_manager/urls.py` (1) |
| `league_manager` | template | 88 | `league_manager/templates/demo/demo_info.html` (14), `league_manager/templates/includes/site_header.html` (9), `league_manager/templates/includes/site_footer.html` (8), `league_manager/templates/team/team_navigation.html` (7), `league_manager/templates/base.html` (6) |
| `league_table` | frontend | 7 | `league_table/templates/leaguetable/all_schedules_list.html` (7) |
| `league_table` | python | 18 | `league_table/models.py` (18) |
| `league_table` | template | 42 | `league_table/templates/leaguetable/league_table.html` (35), `league_table/templates/leaguetable/all_schedules_list.html` (4), `league_table/templates/leaguetable/overview_table.html` (3) |
| `liveticker` | frontend | 780 | `liveticker/src/v2/components/GamedaySection.tsx` (75), `liveticker/src/v2/components/Scoreboard.tsx` (66), `liveticker/src/v2/eventTypes.ts` (66), `liveticker/src/v2/components/EventList.tsx` (50), `liveticker/src/v2/components/ShareButton.tsx` (47) |
| `liveticker` | template | 21 | `liveticker/templates/liveticker/swiss_standings.html` (12), `liveticker/index.html` (2), `liveticker/public/index.html` (2), `liveticker/templates/liveticker/v2.html` (2), `liveticker/v2.html` (2) |
| `matchreport` | frontend | 7 | `matchreport/templates/matchreport/gameday_detail.html` (7) |
| `matchreport` | python | 3 | `matchreport/views.py` (2), `matchreport/apps.py` (1) |
| `matchreport` | template | 46 | `matchreport/templates/matchreport/gameday_detail.html` (30), `matchreport/templates/matchreport/gameday_list.html` (16) |
| `officials` | frontend | 351 | `officials/templates/officials/gameofficial_import_upload.html` (318), `officials/templates/officials/selfservice/_staff_official_picker.html` (11), `officials/static/officials/js/all_teams_search.js` (8), `officials/static/officials/js/statistics_toggle.js` (7), `officials/templates/officials/moodle_report.html` (5) |
| `officials` | python | 62 | `officials/forms_selfservice.py` (15), `officials/forms.py` (9), `officials/api/views.py` (8), `officials/models.py` (7), `officials/selfservice/views/external.py` (6) |
| `officials` | template | 352 | `officials/templates/officials/profile_gamelist.html` (53), `officials/templates/officials/officials_list.html` (45), `officials/templates/officials/game_officials_list.html` (29), `officials/templates/officials/selfservice/external_multi_form.html` (23), `officials/templates/officials/gameofficial_import_upload.html` (18) |
| `packages` | frontend | 314 | `packages/ls-client/src/vocabulary.ts` (66), `packages/ls-client/src/vocabulary.contract.ts` (44), `packages/ls-client/eslint/apiTypes.mjs` (32), `packages/ls-client/src/permissions.ts` (30), `packages/ls-client/scripts/generate-vocabulary.mjs` (28) |
| `passcheck` | frontend | 471 | `passcheck/src/components/RosterOverview.tsx` (104), `passcheck/src/components/PlayerModal.tsx` (89), `passcheck/src/components/GameOverview.tsx` (34), `passcheck/src/utils/api.shared.ts` (25), `passcheck/eslint.config.mjs` (24) |
| `passcheck` | python | 9 | `passcheck/forms.py` (7), `passcheck/service/eligibility_validation.py` (2) |
| `passcheck` | template | 53 | `passcheck/templates/passcheck/roster_list.html` (17), `passcheck/templates/passcheck/forms/playerlist_form.html` (8), `passcheck/templates/passcheck/forms/playerlist_transfer_form.html` (8), `passcheck/templates/passcheck/player_gamedays_list.html` (7), `passcheck/templates/passcheck/playerlist_transfer_list.html` (5) |
| `root` | frontend | 29 | `load-test-k6.js` (29) |
| `scorecard` | frontend | 1316 | `scorecard/src/components/scorecard/Officials.jsx` (98), `scorecard/src/components/scorecard/Finalize.jsx` (81), `scorecard/src/components/scorecard/Details.jsx` (68), `scorecard/src/components/scorecard/Halftime.jsx` (66), `scorecard/src/components/layout/InputDropdown.jsx` (60) |
| `scorecard` | template | 5 | `scorecard/index.html` (2), `scorecard/public/index.html` (2), `scorecard/templates/scorecard/index.html` (1) |
| `scorecard_v2` | frontend | 5780 | `scorecard_v2/src/screens/GameSetup.tsx` (306), `scorecard_v2/src/screens/tracking-flow/TrackingPanels.tsx` (288), `scorecard_v2/src/components/sheets/SeriesSheet.tsx` (228), `scorecard_v2/src/components/EventLog.tsx` (203), `scorecard_v2/src/components/sheets/EditSheet.tsx` (198) |
| `scorecard_v2` | python | 2 | `scorecard_v2/views.py` (2) |
| `scorecard_v2` | template | 8 | `scorecard_v2/static/scorecard_v2/offline.html` (5), `scorecard_v2/index.html` (1), `scorecard_v2/static/scorecard_v2/app-shell.html` (1), `scorecard_v2/templates/scorecard_v2/index.html` (1) |
| `scripts` | frontend | 341 | `scripts/check_complexity_budget.mjs` (103), `scripts/check_props_budget.mjs` (88), `scripts/stage/e2e-game-test.js` (69), `scripts/stage/setup-gameday-for-today.js` (36), `scripts/stage/find-game-id.js` (27) |
| `share` | frontend | 595 | `share/src/generator/App.tsx` (193), `share/src/components/TeamBlock.tsx` (43), `share/src/widget/App.tsx` (40), `share/src/components/StandingsTable.tsx` (34), `share/src/lib/generator.ts` (34) |
| `share` | template | 3 | `share/templates/share/widget.html` (2), `share/templates/share/generator.html` (1) |
| `teammanager` | frontend | 4 | `teammanager/templates/showAchievements.html` (4) |
| `teammanager` | python | 2 | `teammanager/views.py` (2) |
| `teammanager` | template | 49 | `teammanager/templates/uploadplayerscsv.html` (15), `teammanager/templates/Teamdetail.html` (12), `teammanager/templates/showAchievements.html` (6), `teammanager/templates/showTeams.html` (5), `teammanager/templates/createTeam.html` (3) |
| `tests` | frontend | 554 | `tests/load/report-generator.js` (187), `tests/load/load-test-gameday-orchestrator.js` (87), `tests/load/load-test-helpers/performer-gameday.js` (83), `tests/load/load-test-helpers/logging.js` (45), `tests/load/load-test-helpers/gameday-discovery.js` (37) |

**Total candidate strings: 19649**
